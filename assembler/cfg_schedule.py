"""Cross-block issue distances and path-local scoreboard obligations."""
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush

from .sass_cfg import CONTROL_FLOW
from .sass_dependencies import access_gap, edge_gap, dependency_graph
from .sass_depcheck import RD_SCBD, RD_WR_SCBD, WR_SCBD
from .stall_solver import solve_stalls
from .scheduling_profile import PROFILE


def opaque_scoreboard(op):
    return op.manual or 'opaque_scoreboard' in op.protocols


@dataclass(frozen=True)
class ShortGap:
    path: tuple
    required: int
    reason: str
    sb: int | None = None

    def describe(self, controls):
        elapsed = sum(controls[k].stall for k in self.path[:-1])
        return f'{self.reason} requires {self.required} cycles, has {elapsed} on path {self.path}'


def walk_after(origin, cfg, controls, stops, limit=None):
    """Shortest live path to each instruction, including a later visit to origin.

    Edge weight is the stall on the issuing instruction. A kill is processed
    after yielding the consumer. Positive weights make one best age per PC
    sufficient for this particular reaching access, including irreducible CFGs.
    """
    distance, parent, pending = {}, {}, []

    def push(j, age, prev):
        if limit is not None and age >= limit:
            return
        if j not in distance or age < distance[j]:
            distance[j] = age
            parent[j] = prev
            heappush(pending, (age, j))

    for j in cfg.successors[origin]:
        push(j, controls[origin].stall, None)
    while pending:
        age, j = heappop(pending)
        if age != distance[j]:
            continue
        yield j, age, parent
        if not stops(j):
            for k in cfg.successors[j]:
                push(k, age + controls[j].stall, j)


def path_to(origin, j, parent):
    reverse = []
    while j is not None:
        reverse.append(j)
        j = parent[j]
    return (origin, *reversed(reverse))


def fixed_gaps(ops, cfg, controls, model):
    # Determine a stopping age per reaching access. If a possible consumer
    # lacks a rule, keep walking until overwritten to diagnose reachable pairs.
    users = defaultdict(dict)
    for j in cfg.reachable:
        op = ops[j]
        for write, accesses in ((False, op.reads), (True, op.writes)):
            for reg, roles in accesses.items():
                for role in roles:
                    users[reg][write, op.name, role, op.conditions] = op

    # Horizons always use the base table. Variant, operand and placement
    # restrictions only reduce an actual edge, never this search bound.
    inside_block = {j for block in cfg.blocks for j in range(block.start + 1, block.stop)}
    limits = {}
    for i in sorted(cfg.reachable):
        a = ops[i]
        for write, accesses in ((False, a.reads), (True, a.writes)):
            for reg, roles in accesses.items():
                for first in roles:
                    signature = (reg, write, a.name, a.cls, first, a.conditions)
                    if signature not in limits:
                        gaps = []
                        for (dest_write, _, role, _conditions), b in users[reg].items():
                            if not write and not dest_write:
                                continue
                            dep = ('OUTPUT' if write else 'ANTI') if dest_write else 'TRUE'
                            gaps.append(access_gap(model, a, b, dep, reg, first, role))
                        limits[signature] = None if None in gaps else max(gaps, default=0)

                    def killed(j):
                        return reg in ops[j].writes and reg not in ops[j].partial

                    limit = limits[signature]
                    adjacent_pc = i + 1 if a.raw_endpoints and i + 1 in inside_block else None
                    for j, age, parent in walk_after(i, cfg, controls, killed, limit):
                        b = ops[j]
                        targets = [('OUTPUT' if write else 'ANTI', b.writes)]
                        if write:
                            targets.append(('TRUE', b.reads))
                        for dep, target in targets:
                            for second in target.get(reg, ()):
                                gap, why = edge_gap(model, a, b, dep, reg, first, second,
                                                    adjacent_pc == j and parent[j] is None)
                                if gap is None or gap > age:
                                    path = path_to(i, j, parent)
                                    if gap is None:
                                        raise ValueError(f'no latency rule for {why} on path {path}')
                                    yield ShortGap(path, gap, why)

                    # A partial writer can survive another lap. The shortest
                    # visit to its neighbour is adjacent, a later visit isn't.
                    if (write and adjacent_pc is not None and reg in a.partial
                            and cfg.successors[i] == (adjacent_pc,) and not killed(adjacent_pc)):
                        suffix_limit = None if limit is None else limit - controls[i].stall
                        for j, age, parent in walk_after(adjacent_pc, cfg, controls, killed, suffix_limit):
                            if j != adjacent_pc:
                                continue
                            for second in ops[j].reads.get(reg, ()):
                                gap, why = edge_gap(model, a, ops[j], 'TRUE', reg, first, second, False)
                                if gap is not None and gap > controls[i].stall + age:
                                    yield ShortGap((i, *path_to(adjacent_pc, j, parent)), gap, why)

    for edge in PROFILE.issue_edges:
        if not any(ops[j].name == edge.consumer for j in cfg.reachable):
            continue
        for i in sorted(cfg.reachable):
            gap = edge.gap(model, ops[i])
            if gap:
                for j, _, parent in walk_after(i, cfg, controls, lambda _: False, gap):
                    if ops[j].name == edge.consumer:
                        yield ShortGap(path_to(i, j, parent), gap, edge.reason(ops[i]))

    for i in sorted(cfg.reachable):
        a = ops[i]
        if not a.pipes or a.pipe_gap <= 1:
            continue
        same_pipe = lambda j, pipes=a.pipes: bool(pipes & ops[j].pipes)
        for j, age, parent in walk_after(i, cfg, controls, same_pipe):
            if not same_pipe(j):
                continue
            if age >= a.pipe_gap:
                continue
            pipe = ', '.join(sorted(a.pipes & ops[j].pipes))
            yield ShortGap(path_to(i, j, parent), a.pipe_gap,
                           f'PIPE({pipe}) {a.name} -> {ops[j].name}')


def event_fields(op):
    if op.cls in (WR_SCBD, RD_WR_SCBD) and (op.writes or 'implicit_write_claim' in op.protocols):
        yield 'wr_sb', op.writes
    if op.cls in (RD_SCBD, RD_WR_SCBD) and op.reads:
        yield 'rd_sb', op.reads


def can_wait(op, model, guard_result=False):
    return (op.name not in CONTROL_FLOW or op.name in model.groups[PROFILE.wait_group]
            or (guard_result and 'execution_predicate_wait' in op.protocols))


def claim_req_gaps(ops, cfg, controls):
    """Check actual matching claims against each consumer's wait mechanism."""
    horizon = max(PROFILE.req_gap, PROFILE.operand_gap)
    for i in sorted(cfg.reachable):
        # Encoded claims need time to become waitable even if the result
        # is external memory state (e.g. FENCE.VIEW.ASYNC.S at 87a i77).
        c = controls[i]
        if c.stall >= horizon or c.wr_sb == c.rd_sb == PROFILE.none:
            continue
        claims = {c.wr_sb, c.rd_sb} - {PROFILE.none}
        for j, age, parent in walk_after(i, cfg, controls, lambda _: False, horizon):
            for sb in claims:
                if age < PROFILE.req_gap and sb in controls[j].req_bits:
                    yield ShortGap(path_to(i, j, parent), PROFILE.req_gap, f'claim to req on SB{sb}', sb)
                if age < PROFILE.operand_gap and ops[j].depbar_waits_for(sb):
                    yield ShortGap(path_to(i, j, parent), PROFILE.operand_gap,
                                   f'claim to explicit wait on SB{sb}', sb)


@dataclass(frozen=True)
class MissingWait:
    path: tuple
    field: str
    sb: int
    reason: str
    register: tuple | None = None
    guard_wait_pc: int | None = None

    @property
    def guard_result(self):
        return self.guard_wait_pc == self.path[-1]

    def describe(self):
        what = f'missing {self.field} claim' if self.sb == PROFILE.none else f'missing req={{SB{self.sb}}}'
        return f'{what} for {self.reason} on path {self.path}'


def scoreboard_hazards(ops, cfg, controls, model):
    """Follow each event separately. Only a definite wait on its path kills it."""
    # Resolving an execution predicate requires the producing result even
    # when the guarded operation is masked off. Limit the proof to the
    # next instruction in the same block and to this producer's write
    # event. Other outstanding events on the same SB retain their waits.
    inside_block = {j for block in cfg.blocks for j in range(block.start + 1, block.stop)}
    for i in sorted(cfg.reachable):
        a = ops[i]
        guard_user = None
        if i + 1 in inside_block and cfg.successors[i] == (i + 1,):
            if any(ops[i + 1].reads.get(word, set()) & {'Pg', 'UPg'} for word in a.writes):
                guard_user = i + 1
        for field, regs in event_fields(a):
            # Opaque instructions still expose ordinary predicate/GPR results.
            # Their empty implicit claims describe external memory protocols,
            # which carry no register key and remain caller-owned.
            if not regs and opaque_scoreboard(a):
                continue
            sb = getattr(controls[i], field)

            # A PHASECHK completion proves its address and phase have been
            # consumed. If there is no separate read claim, a source overwrite
            # can wait on that completion, including before the predicate is used.
            completion = field == 'wr_sb'
            if field == 'rd_sb' and sb == PROFILE.none and 'result_covers_sources' in a.protocols:
                sb = controls[i].wr_sb
                completion = sb != PROFILE.none

            def settled(j):
                if (j == guard_user and completion and sb in controls[j].req_bits
                        and can_wait(ops[j], model, guard_result=True)):
                    return True
                return (sb in ops[j].depbar_drains or
                        (sb in controls[j].req_bits and can_wait(ops[j], model) and not ops[j].guarded))

            for j, age, parent in walk_after(i, cfg, controls, settled):
                b, control = ops[j], controls[j]
                conflict = regs.keys() & b.writes.keys()
                if field == 'wr_sb':
                    conflict |= regs.keys() & b.reads.keys()
                    # A polling loop may invalidate the cache between loads
                    # without using the loaded GPR on the invalidate itself.
                    if 'cache_invalidate' in b.protocols and 'cache_load' in a.protocols:
                        conflict |= regs.keys()
                reuse = (not cfg.linear and not opaque_scoreboard(b)
                         and sb != PROFILE.none
                         and sb in (control.wr_sb, control.rd_sb))
                guard_result = j == guard_user and completion
                waited = can_wait(b, model, guard_result) and sb in control.req_bits
                if (conflict or reuse) and not waited:
                    why = sorted(conflict) if conflict else 'scoreboard reuse'
                    yield MissingWait(path_to(i, j, parent), field, sb, f'{a.name} -> {b.name} {why}',
                                      guard_wait_pc=guard_user if completion else None)
                if waited:
                    gap = model.gap('TRUE', 'SCOREBOARD', (a.name, 'sBoard', a.conditions),
                                    (b.name, 'sBoard', b.conditions))
                    if gap and gap > age:
                        yield ShortGap(path_to(i, j, parent), gap, f'TRUE(SCOREBOARD[SB{sb}])', sb)


def copy_protocol(ops, cfg, controls, *, fill, domain=None):
    """Serialize commit credits, independently of how many lane groups issue.

    Reserve a domain for all LDGDEPBARs. Drain before *each dynamic commit*
    and at shared accesses / explicit waits, including users on sibling arms.
    Never use the maximum of predecessor counts as a warp-wide bound.
    """
    commits = [i for i in sorted(cfg.reachable) if 'copy_commit' in ops[i].protocols]
    copies = [i for i in cfg.reachable if 'copy_issue' in ops[i].protocols]
    if not copies and not commits:
        return None
    # A full scoreboard wait can settle only copies which a commit has bound.
    # Address aliasing is unknown; require a marker before shared reuse.
    for i in copies:
        for j, _, parent in walk_after(
                i, cfg, controls,
                lambda j: bool(ops[j].protocols & {'copy_commit',
                                                   'copy_external_commit'})):
            if 'copy_use' in ops[j].protocols:
                raise ValueError(f'uncommitted LDGSTS before {ops[j].name} on path {path_to(i, j, parent)}')
    if not commits:
        return None
    if fill:
        named = {ops[i].group_wait for i in cfg.reachable if ops[i].group_wait is not None}
        sb = domain if domain is not None else (named.pop() if len(named) == 1 else PROFILE.copy_sb)
        for i in commits:
            controls[i].wr_sb = sb
    else:
        domains = {controls[i].wr_sb for i in commits}
        if len(domains) != 1 or PROFILE.none in domains:
            raise ValueError('LDGDEPBAR requires a dedicated write scoreboard for copy completion')
        sb = domains.pop()
    for i in cfg.reachable:
        op, c = ops[i], controls[i]
        if ('copy_commit' in op.protocols or 'copy_use' in op.protocols) and not op.depbar_waits_for(sb):
            if fill:
                c.req_bits.add(sb)
            elif sb not in c.req_bits:
                raise ValueError(f'instruction {i} {op.name} requires a full copy-group wait on SB{sb}')
        if 'copy_commit' not in op.protocols and sb in (c.rd_sb, c.wr_sb):
            raise ValueError(f'instruction {i} reuses dedicated copy-group SB{sb}')
    return sb


def constant_load_waits(ops, cfg, controls, model):
    """Keep a result wait on the first use of each reaching constant-load word.

    A wait on an unrelated instruction (especially a new LDC claiming the
    same SB) did not suffice for the BF16 GEMM's batch pointer on sm_120.
    """
    for i in sorted(cfg.reachable):
        a, sb = ops[i], controls[i].wr_sb
        if 'first_use_wait' not in a.protocols or sb == PROFILE.none:
            continue
        for reg in a.writes:
            def done(j):
                b = ops[j]
                c = controls[j]
                return (sb in b.depbar_drains or (reg in b.writes and reg not in b.partial) or
                        (reg in b.reads and not b.guarded and can_wait(b, model)
                         and sb not in (c.wr_sb, c.rd_sb) and sb in c.req_bits))

            for j, _, parent in walk_after(i, cfg, controls, done):
                b = ops[j]
                if ((reg in b.reads or reg in b.writes) and can_wait(b, model)
                        and sb not in controls[j].req_bits):
                    yield MissingWait(path_to(i, j, parent), 'wr_sb', sb, f'{a.name} -> {b.name} {reg}', reg)


def scoreboard_overflow(ops, controls):
    counts = [0] * len(PROFILE.boards)
    for i, (op, c) in enumerate(zip(ops, controls, strict=True)):
        if opaque_scoreboard(op):
            continue
        claims = [sb for sb in (c.wr_sb, c.rd_sb) if sb != PROFILE.none]
        for sb in c.req_bits | op.depbar_drains:
            if not op.guarded:
                counts[sb] = 0
        for sb in claims:
            if sb in c.req_bits and op.guarded:
                counts[sb] = max(counts[sb], 1)
            else:
                counts[sb] += 1
            if counts[sb] > PROFILE.capacity:
                return i, sb
    return None


def verify_controls(ops, cfg, controls, model):
    # The multiblock policy drains on reuse. The existing straight-line
    # allocator can co-claim a slot up to the ordinary 6-bit count limit.
    copy_protocol(ops, cfg, controls, fill=False)
    for i, (op, c) in enumerate(zip(ops, controls, strict=True)):
        fixed = PROFILE.fixed_control(op.name)
        if fixed is not None and (c.stall, c.yield_val) != fixed:
            raise ValueError(f'instruction {i} {op.name}: fixed control requires '
                             f'stall={fixed[0]} yield={fixed[1]}')
        if fixed is None and c.stall < op.minimum:
            raise ValueError(f'instruction {i} {op.name} requires minimum stall {op.minimum}')
        permitted = {field for field, _ in event_fields(op)}
        if 'copy_commit' in op.protocols:
            permitted.add('wr_sb')
        claims = [getattr(c, f) for f in ('wr_sb', 'rd_sb') if getattr(c, f) != PROFILE.none]
        if (not opaque_scoreboard(op)
                and ((len(set(claims)) != len(claims))
                     or any(getattr(c, f) != PROFILE.none
                            for f in {'wr_sb', 'rd_sb'} - permitted))):
            raise ValueError(f'unsupported scoreboard claim at instruction {i} {op.name}')
    for gap in claim_req_gaps(ops, cfg, controls):
        raise ValueError(gap.describe(controls))
    overflow = scoreboard_overflow(ops, controls) if cfg.linear else None
    if overflow:
        i, sb = overflow
        raise ValueError(f'SB{sb} capacity exceeded at instruction {i}')
    for hazard in scoreboard_hazards(ops, cfg, controls, model):
        if isinstance(hazard, MissingWait):
            raise ValueError(hazard.describe())
        raise ValueError(hazard.describe(controls))
    for hazard in constant_load_waits(ops, cfg, controls, model):
        raise ValueError(hazard.describe())
    for gap in fixed_gaps(ops, cfg, controls, model):
        raise ValueError(gap.describe(controls))


def schedule_cfg(ops, cfg, controls, model):
    copy_sb = copy_protocol(ops, cfg, controls, fill=True)
    wr_sb, rd_sb = [sb for sb in PROFILE.order if sb != copy_sb][:2]
    for block in cfg.blocks:
        local = [ops[i] for i in block]
        try:
            stalls = solve_stalls([op.minimum for op in local], dependency_graph(local, model), maximum=PROFILE.max_stall)
        except ValueError as exc:
            raise ValueError(f'block starting at instruction {block.start}: {exc}') from exc
        for i, stall in zip(block, stalls, strict=True):
            controls[i].stall = stall
            for field, _ in event_fields(ops[i]):
                sb = wr_sb if field == 'wr_sb' else rd_sb
                setattr(controls[i], field, sb)
                # A sibling execution group can already own the same slot.
                # Pay the pre-claim wait even at its first static use.
                controls[i].req_bits.add(sb)

    # An untargeted indirect transfer is an opaque CFG boundary.  Fully
    # drain every scoreboard claimed on any reaching path so no asynchronous
    # register or memory completion crosses the branch.
    for pc in cfg.drains:
        controls[pc].req_bits.update(PROFILE.boards)

    repair_controls(ops, cfg, controls, model)


def repair_controls(ops, cfg, controls, model):
    # An extra wait can only settle events. If the consumer has no modeled
    # req, repair a predecessor, then look for other paths bypassing it.
    while True:
        gaps = []
        for hazard in scoreboard_hazards(ops, cfg, controls, model):
            if isinstance(hazard, ShortGap):
                gaps.append(hazard)
                continue
            j = hazard.path[-1]
            if can_wait(ops[j], model, hazard.guard_result):
                controls[j].req_bits.add(hazard.sb)
                # Resume the walk so this new wait kills the event locally.
                continue
            carrier = next((k for k in reversed(hazard.path[1:-1])
                            if can_wait(ops[k], model) and not ops[k].guarded), None)
            if carrier is None:
                raise ValueError(f'{ops[j].name} has no modeled req at {j}; add an intervening '
                                 f'NOP for SB{hazard.sb} on path {hazard.path}')
            controls[carrier].req_bits.add(hazard.sb)
            break
        else:
            gaps.extend(claim_req_gaps(ops, cfg, controls))
            gaps.extend(fixed_gaps(ops, cfg, controls, model))
            if not gaps:
                return
            for gap in gaps:
                _repair_gap(gap, controls)
            continue
        # A wait was moved to an earlier PC. Recompute live paths.


def _repair_gap(gap, controls, ceilings=None):
    slots = gap.path[:-1]
    deficit = gap.required - sum(controls[k].stall for k in slots)
    for k in reversed(slots):
        if deficit <= 0:
            break
        limit = PROFILE.max_stall if ceilings is None else ceilings[k]
        added = min(limit - controls[k].stall, deficit)
        controls[k].stall += added
        deficit -= added
    if deficit > 0:
        bounds = [(i, ceilings[i]) for i in slots if ceilings is not None and ceilings[i] < PROFILE.max_stall]
        detail = f'; pinned stall/yield limits (PC, cycles): {bounds}' if bounds else ''
        raise ValueError(f'{gap.describe(controls)}{detail}. Add an intervening instruction or NOP')
