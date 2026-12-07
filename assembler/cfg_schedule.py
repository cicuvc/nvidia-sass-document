"""Cross-block issue distances and path-local scoreboard obligations."""
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import product

from .sass_dependencies import edge_gap, dependency_graph
from .sass_depcheck import RD_SCBD, RD_WR_SCBD, WR_SCBD
from .stall_solver import solve_stalls
from .scheduling_profile import PROFILE


@dataclass(frozen=True)
class ShortGap:
    path: tuple
    required: int
    reason: str
    sb: int | None = None
    event: str | None = None
    explicit: bool = False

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


def access_paths(i, cfg, controls, killed, limit, adjacent):
    # The first edge and a later loop visit to the same PC have different
    # forwarding eligibility. Walk their distances in separate states.
    origin, offset, prefix = i, 0, ()
    if adjacent:
        origin = i + 1
        offset = controls[i].stall
        if limit is not None and offset >= limit:
            return
        yield origin, offset, True, (), i, {origin: None}
        if killed(origin):
            return
        prefix = (i,)
    remaining = None if limit is None else limit - offset
    for j, age, parent in walk_after(origin, cfg, controls, killed, remaining):
        yield j, age + offset, False, prefix, origin, parent


def fixed_gaps(ops, cfg, controls, model):
    # Determine a stopping age per reaching access. If a possible consumer
    # lacks a rule, keep walking until overwritten to diagnose reachable pairs.
    users = defaultdict(dict)
    for j in cfg.reachable:
        op = ops[j]
        for write, accesses in ((False, op.reads), (True, op.writes)):
            for reg, roles in accesses.items():
                for role in roles:
                    users[reg][write, op.name, op.variant, role, op.conditions] = op

    # Include form-specific lower bounds. Placement-dependent forwarding can
    # shorten an edge only after we have found the actual reaching access.
    inside_block = {j for block in cfg.blocks for j in range(block.start + 1, block.stop)}
    limits = {}
    for i in sorted(cfg.reachable):
        a = ops[i]
        for write, accesses in ((False, a.reads), (True, a.writes)):
            for reg, roles in accesses.items():
                for first in roles:
                    signature = (reg, write, a.name, a.variant, a.cls, first, a.conditions)
                    if signature not in limits:
                        gaps = []
                        for (dest_write, _, _variant, role, _conditions), b in users[reg].items():
                            if not write and not dest_write:
                                continue
                            dep = ('OUTPUT' if write else 'ANTI') if dest_write else 'TRUE'
                            gap, _ = edge_gap(model, a, b, dep, reg, first, role)
                            gaps.append(gap)
                        limits[signature] = None if None in gaps else max(gaps, default=0)

                    def killed(j):
                        return reg in ops[j].writes and reg not in ops[j].partial

                    limit = limits[signature]
                    adjacent = (write and a.raw_endpoints and i + 1 in inside_block
                                and cfg.successors[i] == (i + 1,))
                    for j, age, direct, prefix, origin, parent in access_paths(
                            i, cfg, controls, killed, limit, adjacent):
                        b = ops[j]
                        targets = [('OUTPUT' if write else 'ANTI', b.writes)]
                        if write:
                            targets.append(('TRUE', b.reads))
                        for dep, target in targets:
                            for second in target.get(reg, ()):
                                gap, why = edge_gap(model, a, b, dep, reg, first, second, direct)
                                if gap is None or gap > age:
                                    path = (*prefix, *path_to(origin, j, parent))
                                    if gap is None:
                                        raise ValueError(f'no latency rule for {why} on path {path}')
                                    yield ShortGap(path, gap, why)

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
    if op.cls in (WR_SCBD, RD_WR_SCBD) and (op.writes or op.effects.signal_completion or op.effects.signals):
        yield 'wr_sb', op.writes
    if op.cls in (RD_SCBD, RD_WR_SCBD) and op.reads:
        # Issue-time operands retain their numeric ANTI edges. Only late
        # operands need source-release protection against a later overwrite.
        yield 'rd_sb', {reg: roles for reg, roles in op.reads.items()
                        if not PROFILE.issue_read_connectors.issuperset(roles)}


def can_wait(op, model, guard_result=False):
    return (op.effects.wait_group is None or op.name in model.groups[op.effects.wait_group]
            or (guard_result and op.effects.wait_for_exec))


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
                                   f'claim to explicit wait on SB{sb}', sb, explicit=True)


@dataclass(frozen=True)
class WaitPlacement:
    """Where an ordinary req may satisfy one producer's outstanding event."""
    word: tuple | None = None
    exec_users: frozenset = frozenset()

    def accepts(self, pc, op, model):
        return can_wait(op, model, pc in self.exec_users)

    def may_settle(self, pc, op, model):
        if not self.accepts(pc, op, model):
            return False
        if self.word is not None:
            return not op.guarded and self.word in op.reads
        return not op.guarded or pc in self.exec_users

    def settles(self, pc, op, control, sb, model):
        return self.may_settle(pc, op, model) and (
            self.word is None or sb not in (control.wr_sb, control.rd_sb))


@dataclass(frozen=True)
class MissingWait:
    path: tuple
    field: str
    sb: int
    reason: str
    placement: WaitPlacement
    reuse_field: str | None = None

    def carriers(self, ops, controls, model, sb):
        last = len(self.path) - 1
        for index in range(last, 0, -1):
            pc = self.path[index]
            if (self.placement.accepts(pc, ops[pc], model) if index == last else
                    self.placement.settles(pc, ops[pc], controls[pc], sb, model)):
                yield pc

    def describe(self):
        what = f'missing {self.field} claim' if self.sb == PROFILE.none else f'missing req={{SB{self.sb}}}'
        return f'{what} for {self.reason} on path {self.path}'


def scoreboard_hazards(ops, cfg, controls, model, *, origin=None, claim_field=None):
    """Follow a claim separately from other events sharing the same board."""
    origins = sorted(cfg.reachable) if origin is None else (origin,)
    for i in origins:
        a = ops[i]
        for field, regs in event_fields(a):
            result = field == 'wr_sb'
            signals = a.effects.signals if result else frozenset()
            if not regs and not signals:
                continue  # external completion with no modeled consumer
            # An explicitly assigned event has its own lifetime. Otherwise a
            # later milestone on this instruction can prove its completion.
            claim = next((f for f in a.claim_fields(field)
                          if getattr(controls[i], f) != PROFILE.none), field)
            if claim_field is not None and claim != claim_field:
                continue
            sb = getattr(controls[i], claim)
            users = cfg.exec_users.get(i, frozenset()) if claim == 'wr_sb' else frozenset()
            placements = [WaitPlacement(exec_users=users)]
            if field == 'wr_sb' and a.effects.result_wait == 'first_access' and sb != PROFILE.none:
                placements.extend(WaitPlacement(word) for word in regs)

            for placement in placements:
                word = placement.word

                def settled(j):
                    b, c = ops[j], controls[j]
                    return (sb in b.depbar_drains or
                            (word is not None and word in b.writes and word not in b.partial) or
                            (sb in c.req_bits and placement.settles(j, b, c, sb, model)))

                for j, age, parent in walk_after(i, cfg, controls, settled):
                    b, c = ops[j], controls[j]
                    if word is not None:
                        if word not in b.reads and word not in b.writes:
                            continue
                        if placement.accepts(j, b, model) and sb not in c.req_bits:
                            yield MissingWait(path_to(i, j, parent), field, sb,
                                              f'{a.name} -> {b.name} {word}', placement)
                        continue

                    conflict = regs.keys() & b.writes.keys()
                    if field == 'wr_sb':
                        conflict |= regs.keys() & b.reads.keys()
                    order = signals & b.effects.requires
                    reuse = None
                    if not cfg.linear and sb != PROFILE.none and not conflict and not order:
                        reuse = next((f for f in ('wr_sb', 'rd_sb')
                                      if sb == getattr(c, f) and f not in b.external_fields), None)
                    waited = sb in c.req_bits and placement.accepts(j, b, model)
                    if (conflict or order or reuse) and not waited:
                        why = sorted(conflict) or sorted(order) or 'scoreboard reuse'
                        yield MissingWait(path_to(i, j, parent), field, sb,
                                          f'{a.name} -> {b.name} {why}', placement, reuse)
                    if waited:
                        gap = model.gap('TRUE', 'SCOREBOARD', (a.name, 'sBoard', a.conditions),
                                        (b.name, 'sBoard', b.conditions))
                        if gap and gap > age:
                            yield ShortGap(path_to(i, j, parent), gap, f'TRUE(SCOREBOARD[SB{sb}])', sb, field)


def group_domains(ops, cfg, pins):
    """Possible dedicated boards for commit credits, respecting all hard pins."""
    domains = {}
    for g in PROFILE.async_groups:
        sites = [i for i in sorted(cfg.reachable) if ops[i].name in g.commit]
        if not sites:
            continue
        allowed = set(PROFILE.boards)
        for i in sorted(cfg.reachable):
            p, op = pins[i], ops[i]
            if op.name in g.commit:
                if 'wr_sb' in p:
                    allowed.intersection_update((p['wr_sb'],))
            else:
                allowed.difference_update((p.get('wr_sb'), p.get('rd_sb')))
            if op.name in g.use | g.commit and 'req_bits' in p:
                allowed.intersection_update(sb for sb in PROFILE.boards if sb in p['req_bits']
                                            or op.depbar_waits_for(sb))
            if not allowed:
                raise ValueError(f'instruction {i}: pinned controls leave no dedicated {g.name} scoreboard')
        named = [op.group_wait for op in ops if op.group_wait is not None]
        order = dict.fromkeys([*named, PROFILE.group_preferences[g.name], *PROFILE.order])
        domains[g.name] = [sb for sb in order if sb in allowed]
    for assignment in product(*domains.values()):
        if len(set(assignment)) == len(assignment):
            yield dict(zip(domains, assignment, strict=True))


def async_groups(ops, cfg, controls, *, allocation=None):
    """Bind issued work to commit credits and require completion before use.

    An external commit transfers ownership to a caller-supplied protocol.
    Draining before each dynamic commit also bounds credits across sibling
    execution groups, for which per-path counts cannot simply be joined.
    """
    reserved = set()
    for g in PROFILE.async_groups:
        commits = []
        for i in sorted(cfg.reachable):
            if ops[i].name in g.commit:
                commits.append(i)
            if ops[i].name not in g.issue:
                continue
            for j, _, parent in walk_after(i, cfg, controls,
                    lambda j: not ops[j].guarded and ops[j].name in g.commit | g.external_commit):
                if ops[j].name in g.use:
                    raise ValueError(f'uncommitted {ops[i].name} before {ops[j].name} on path {path_to(i, j, parent)}')
        if not commits:
            continue
        if allocation is not None:
            for i in commits:
                controls[i].wr_sb = allocation[g.name]
        boards = {controls[i].wr_sb for i in commits}
        if len(boards) != 1 or PROFILE.none in boards or reserved & boards:
            raise ValueError(f'{g.name} requires a dedicated write scoreboard for completion')
        sb = boards.pop()
        reserved.add(sb)
        for i in sorted(cfg.reachable):
            op, c = ops[i], controls[i]
            if op.name in g.commit | g.use and not op.depbar_waits_for(sb):
                if allocation is not None:
                    c.req_bits.add(sb)
                elif sb not in c.req_bits:
                    raise ValueError(f'instruction {i} {op.name} requires a full {g.name} wait on SB{sb}')
            if (op.name not in g.commit and sb == c.wr_sb) or sb == c.rd_sb:
                raise ValueError(f'instruction {i} reuses dedicated {g.name} SB{sb}')
    return reserved


def scoreboard_overflow(ops, controls):
    counts = [0] * len(PROFILE.boards)
    for i, (op, c) in enumerate(zip(ops, controls, strict=True)):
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


def validate_claims(i, op, c, *, pinned=False):
    if any(sb != PROFILE.none and sb not in PROFILE.boards for sb in (c.wr_sb, c.rd_sb)):
        raise ValueError(f'instruction {i} {op.name}: invalid scoreboard claim')
    permitted = {field for field, _ in event_fields(op)} | op.external_fields
    if any(op.name in group.commit for group in PROFILE.async_groups):
        permitted.add('wr_sb')
    claims = {f for f in ('wr_sb', 'rd_sb') if getattr(c, f) != PROFILE.none}
    if pinned and claims - permitted:
        raise ValueError(f'instruction {i} {op.name}: unsupported pinned {min(claims - permitted)}')
    if claims - permitted or (len(claims) == 2 and c.wr_sb == c.rd_sb
                              and not claims <= op.external_fields):
        raise ValueError(f'unsupported scoreboard claim at instruction {i} {op.name}')


def verify_controls(ops, cfg, controls, model):
    # The multiblock policy drains on reuse. The existing straight-line
    # allocator can co-claim a slot up to the ordinary 6-bit count limit.
    async_groups(ops, cfg, controls)
    for i, (op, c) in enumerate(zip(ops, controls, strict=True)):
        fixed = PROFILE.fixed_control(op.name)
        if fixed is not None and (c.stall, c.yield_val) != fixed:
            raise ValueError(f'instruction {i} {op.name}: fixed control requires '
                             f'stall={fixed[0]} yield={fixed[1]}')
        if fixed is None and c.stall < op.minimum:
            raise ValueError(f'instruction {i} {op.name} requires minimum stall {op.minimum}')
        validate_claims(i, op, c)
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
    for gap in fixed_gaps(ops, cfg, controls, model):
        raise ValueError(gap.describe(controls))


def schedule_cfg(ops, cfg, controls, model):
    allocation = next(group_domains(ops, cfg, [{}] * len(ops)), None)
    if allocation is None:
        raise ValueError('no distinct scoreboards available for async groups')
    reserved = async_groups(ops, cfg, controls, allocation=allocation)
    wr_sb, rd_sb = [sb for sb in PROFILE.order if sb not in reserved][:2]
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
            if hazard.sb == PROFILE.none:
                raise ValueError(hazard.describe())
            carrier = next(hazard.carriers(ops, controls, model, hazard.sb), None)
            if carrier is None:
                raise ValueError(f'{ops[j].name} has no modeled req at {j}; add an intervening '
                                 f'NOP for SB{hazard.sb} on path {hazard.path}')
            controls[carrier].req_bits.add(hazard.sb)
            if carrier != j:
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
