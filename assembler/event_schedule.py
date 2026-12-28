"""Construct controls for a fixed instruction order from logical completion events."""
from collections import Counter, defaultdict, deque

from .cfg_schedule import (can_wait, claim_req_gaps, event_fields, fixed_gaps,
                           place_waits, scoreboard_hazards, scoreboard_overflow, _repair_gap)
from .cfg_scoreboards import bounded_credits
from .operand import Sched
from .sass_dependencies import dependency_graph
from .scheduling_profile import PROFILE
from .stall_solver import Gap, StallCapacityError, solve_stalls


def _repair_paths(gaps, controls, ceilings, prefix):
    # Group by producer and visit a path before any of its extensions.
    # A stall before the nearer consumer covers the farther one too. Tuple
    # accesses can otherwise visit their words in hash-dependent order.
    for gap in sorted(gaps, key=lambda g: (g.path, -g.required, g.reason)):
        _repair_gap(gap, controls, ceilings, prefix)


def _deadlines(ops, cfg):
    """Nearest consumer in the block, or len(ops) for an obligation live on exit."""
    uses = []
    for op in ops:
        keys = [('wr_sb', word) for word in op.reads.keys() | op.writes.keys()]
        keys.extend(('rd_sb', word) for word in op.writes)
        keys.extend(('signal', tag) for tag in op.effects.requires)
        uses.append(keys)
    for pc, op in enumerate(ops):
        for field, consumers in op.completion_users.items():
            for j in consumers:
                uses[j].append(('event', (pc, field)))
    # Reachability suffices: any intervening overwrite is itself a deadline
    # for both a pending write and a late read of the same physical word.
    bits = {key: 1 << i for i, key in enumerate(dict.fromkeys(k for row in uses for k in row))}
    parents = defaultdict(list)
    incoming = {}
    outgoing = defaultdict(int)
    for block in cfg.blocks:
        mask = 0
        for pc in block:
            for key in uses[pc]:
                mask |= bits[key]
        incoming[block.start] = mask
        for target in cfg.successors[block[-1]]:
            parents[target].append(block.start)
    pending = deque(reversed(incoming))
    while pending:
        target = pending.popleft()
        for pred in parents[target]:
            outgoing[pred] |= incoming[target]
            added = incoming[target] & ~incoming[pred]
            if added:
                incoming[pred] |= added
                pending.append(pred)

    deadlines = [{} for _ in ops]
    for block in cfg.blocks:
        nearest = {}
        live = outgoing[block.start]
        for pc in reversed(block):
            op = ops[pc]
            fields = dict(event_fields(op))
            for field in ('wr_sb', 'rd_sb'):
                keys = [(field, word) for word in fields.get(field, ())]
                if field == 'wr_sb' and field in fields:
                    keys.extend(('signal', tag) for tag in op.effects.signals)
                if field in op.completion_users:
                    keys.append(('event', (pc, field)))
                end = min((nearest[k] for k in keys if k in nearest), default=None)
                if end is not None:
                    deadlines[pc][field] = end
                elif any(bits.get(k, 0) & live for k in keys):
                    deadlines[pc][field] = len(ops)
            for key in uses[pc]:
                nearest[key] = pc
    return deadlines


def _choose_board(choices, active, end, allow_share, incoming_busy, rng):
    """Return the physical counter and whether to keep previous claims live."""
    if rng is not None:
        sb = rng.choice(choices)
        share = (allow_share and sb in active and not active[sb][2]
                 and active[sb][1] < PROFILE.capacity and rng.randrange(2))
        return sb, share
    share = [sb for sb in choices if allow_share
             and sb in active and active[sb][0] == end and active[sb][1] < PROFILE.capacity
             and not active[sb][2]]
    free = [sb for sb in choices if sb not in active]
    if share:
        return share[0], True
    if free:
        return next((b for b in free if b not in incoming_busy), free[0]), False
    return min(choices, key=lambda b: active[b][0]), False


class _ClaimGroups:
    """Local hints for packing ordinary claims under pressure.

    Keep late source releases apart from result writes. An address can be
    needed long before the load returns. Safety still comes from the path
    verifier and credit analysis after all blocks are colored.
    """

    def __init__(self, block, deadlines, cfg):
        self.outside = len(deadlines)
        self.limit = cfg.sharing.limit if cfg.sharing else PROFILE.capacity
        self.tags = {}  # counter -> (claim field, last mnemonic)
        self.opposite = {}  # next claim of the other kind, possibly at this PC
        other = {'rd_sb': 'wr_sb', 'wr_sb': 'rd_sb'}
        next_pc = {}
        for pc in reversed(block):
            for field in deadlines[pc]:
                next_pc[field] = pc
            for field in deadlines[pc]:
                if other[field] in next_pc:
                    self.opposite[pc, field] = next_pc[other[field]]

    def match(self, pc, tag, end, choices, active):
        compatible = [b for b in choices if b in active and self.tags[b][0] == tag[0]
                      and not active[b][2] and active[b][1] < self.limit]
        if not compatible:
            return None
        # A live-out deadline is unknown. Only merge those under pressure.
        if end < self.outside:
            for b in compatible:
                if active[b][0] == end:
                    return b
        # Reserve the last free counter if a dual claim would otherwise
        # have to drain the existing group before it could issue.
        opposite = self.opposite.get((pc, tag[0]))
        free = sum(b not in active for b in choices)
        if free and not (opposite is not None and free == 1
                         and len(compatible) == len(choices) - 1 and opposite < end
                         and all(active[b][0] > opposite for b in compatible)):
            return None
        return min(compatible, key=lambda b: (self.tags[b] != tag, abs(active[b][0] - end),
                                              active[b][1]))


def _color_block(block, ops, cfg, controls, deadlines, boards, model, incoming_busy, rng,
                 grouped=False):
    active = {}
    groups = _ClaimGroups(block, deadlines, cfg) if grouped and rng is None else None
    for pc in block:
        op, control = ops[pc], controls[pc]
        for sb, (end, _, _) in list(active.items()):
            if end <= pc and can_wait(op, model):
                control.req_bits.add(sb)
            if not op.guarded and (sb in control.req_bits or sb in op.depbar_drains):
                del active[sb]
        # A later completion milestone can cover an earlier one on the same
        # instruction (e.g. PHASECHK result also releases its address).
        ends = {}
        for event, end in deadlines[pc].items():
            fields = (event,) if event in op.completion_users else op.claim_fields(event)
            legal = [f for f in fields if f in op.encodable_claims]
            if not legal:
                raise ValueError(f'instruction {pc} {op.name}: no encodable claim for {event}')
            field = next((f for f in legal if f in ends or getattr(control, f) != PROFILE.none), legal[0])
            ends[field] = min(end, ends.get(field, end))
        for field, end in ends.items():
            if getattr(control, field) != PROFILE.none:
                continue  # a protocol already owns this claim
            choices = [sb for sb in boards if sb not in (control.wr_sb, control.rd_sb)]
            if not choices:
                raise ValueError(f'instruction {pc}: no scoreboard available for {field}')
            if rng is not None:
                # Sometimes move the wait forward, including onto another
                # pending wait. Path checking still enforces first-access reqs.
                limit = min(end, block.stop)
                if pc + 1 < limit and rng.randrange(3) == 0:
                    carriers = [j for j in range(pc + 1, limit)
                                if not ops[j].guarded and can_wait(ops[j], model)]
                    aligned = [t for t, _, _ in active.values() if t in carriers]
                    if carriers:
                        end = rng.choice(aligned or carriers)
            sb = None
            if groups and not op.guarded:
                sb = groups.match(pc, (field, op.name), end, choices, active)
            if sb is None:
                allow_share = not groups and cfg.linear and end < len(ops) and not op.guarded
                sb, share = _choose_board(choices, active, end, allow_share, incoming_busy, rng)
            else:
                share = True
            if groups:
                groups.tags[sb] = field, op.name
            if share:
                # One wait drains all co-claims, even with different deadlines.
                end = min(active[sb][0], end)
            elif sb in active:
                control.req_bits.add(sb)
                prev, _, _ = active.pop(sb)
                if op.guarded:
                    end = min(prev, end)
            if not cfg.linear:
                # A sibling execution group can already be using this counter.
                control.req_bits.add(sb)
            active[sb] = end, active.get(sb, (end, 0, False))[1] + 1, op.guarded
            setattr(control, field, sb)
        if not op.guarded:
            incoming_busy.difference_update(control.req_bits | op.depbar_drains)
    return incoming_busy | active.keys()


def _prune_repeated_waits(ops, cfg, controls, model):
    """Discard repeated ordinary waits after an unconditional local drain.

    place_waits walks in producer order. A younger co-claim may turn out
    to need the same counter earlier than a previously visited producer.
    Never carry this fact across a join or an execution-group boundary.
    """
    changed = False
    for block in cfg.blocks:
        empty = set()
        for pc in block:
            op, c = ops[pc], controls[pc]
            if op.name in PROFILE.execution_boundaries:
                empty.clear()
            if not op.guarded and c.req_bits and can_wait(op, model):
                if not c.req_bits.isdisjoint(empty):
                    c.req_bits.difference_update(empty)
                    changed = True
                empty.update(cfg.sharing.boards.intersection(c.req_bits))
            empty.discard(c.wr_sb)
            empty.discard(c.rd_sb)
    if changed:
        # A zero count does not discharge per-word first-access rules
        # (e.g. LDC). Restore every such wait before solving distances.
        place_waits(ops, cfg, controls, model)


def plan_controls(ops, cfg, model, *, owners=None, full_waits=None, reuse_masks=None, sampling=None,
                  grouped=False):
    owners = owners or {}
    controls = [Sched(stall=op.minimum) for op in ops]
    for pc, mask in (reuse_masks or {}).items():
        controls[pc].batch_t = mask
    for pc, sb in full_waits or ():
        controls[pc].req_bits.add(sb)
    for sb, sites in owners.items():
        for pc, field in sites:
            setattr(controls[pc], field, sb)
            # Copy commits can accumulate across divergence. The copy FIFO
            # backpressures issue when full. Other dedicated claims retain
            # the conservative reuse rule for their finite counter.
            if not cfg.linear and ops[pc].name not in PROFILE.commit_ops:
                controls[pc].req_bits.add(sb)
    boards = [sb for sb in PROFILE.order if sb not in owners]
    rng = None
    if sampling is not None:
        boards, rng = sampling.pool(boards)
    deadlines = _deadlines(ops, cfg)
    # Avoid colors still occupied on an already colored predecessor. All
    # CFG policies start from conservative pre-claim waits.
    busy = defaultdict(set)
    for block in cfg.blocks:
        live = _color_block(block, ops, cfg, controls, deadlines, boards, model,
                            busy.pop(block.start, set()), rng,
                            grouped and (cfg.linear or cfg.sharing is not None))
        for target in cfg.successors[block[-1]]:
            busy[target].update(live)
    for pc in cfg.drains:
        controls[pc].req_bits.update(PROFILE.boards)

    if cfg.linear:
        scoreboard_overflow(ops, controls, prevent=True)
    elif cfg.sharing is not None:
        # Keep the conservative coloring (and RNG stream) identical. Only
        # remove ordinary pre-claim waits. Rebuild every data/order wait
        # on every reaching path before bounding the credit count.
        for pc in cfg.reachable:
            c = controls[pc]
            if pc not in cfg.drains and not ops[pc].guarded:
                c.req_bits.difference_update(cfg.sharing.boards.intersection((c.wr_sb, c.rd_sb)))
    place_waits(ops, cfg, controls, model)
    if cfg.sharing is not None:
        _prune_repeated_waits(ops, cfg, controls, model)
        bounded_credits(ops, cfg, controls, model, repair=True)
    _time_controls(ops, cfg, controls, model, prefer_entry=grouped and cfg.sharing is not None)
    return controls


def _acyclic_prefix(cfg):
    """Instructions unreachable from a cycle, including loop preheaders."""
    tails = {block.start: cfg.successors[block[-1]] for block in cfg.blocks}
    incoming = Counter(pc for targets in tails.values() for pc in targets)
    ready = [pc for pc in tails if not incoming[pc]]
    while ready:
        for target in tails[ready.pop()]:
            incoming[target] -= 1
            if not incoming[target]:
                ready.append(target)
    if not any(incoming.values()):
        return frozenset()  # No loop, so all positions have equal priority.
    return frozenset(pc for block in cfg.blocks if not incoming[block.start] for pc in block)


def _time_controls(ops, cfg, controls, model, *, prefer_entry=False):
    ceilings = [PROFILE.max_stall] * len(ops)
    for pc, op in enumerate(ops):
        if controls[pc].batch_t or op.keep_group_for:
            ceilings[pc] = PROFILE.max_wait
        fixed = PROFILE.fixed_control(op.name)
        if fixed is not None:
            ceilings[pc] = controls[pc].stall = fixed[0]

    # Put all local constraints in the same interval solve, so register and
    # scoreboard gaps can share the same stall cycles. Loops have no single
    # static issue time per PC: check their actual shortest paths separately.
    starts = {i: block.start for block in cfg.blocks for i in block}
    local = defaultdict(list)
    cross = []
    for gaps in (claim_req_gaps(ops, cfg, controls), scoreboard_hazards(ops, cfg, controls, model)):
        for gap in gaps:
            a, b = gap.path[0], gap.path[-1]
            base = starts[a]
            if starts[b] == base and all(pc == a + n for n, pc in enumerate(gap.path)):
                local[base].append(Gap(a - base, b - base, gap.required, gap.reason))
            else:
                cross.append(gap)
    for block in cfg.blocks:
        edges = dependency_graph([ops[i] for i in block], model)
        edges.extend(local[block.start])
        caps = [ceilings[i] for i in block]
        try:
            stalls = solve_stalls([controls[i].stall for i in block], edges,
                                  maximum=PROFILE.max_stall, ceilings=caps, pc_base=block.start)
        except StallCapacityError as error:
            for pc in error.path[:-1]:
                if ops[pc].keep_group_for:
                    from .reuse_planner import ReuseConstraintError
                    raise ReuseConstraintError(*ops[pc].keep_group_for, 'stall-range',
                                               f'i{pc} cannot end its group. {error}') from error
            raise
        for pc, stall in zip(block, stalls, strict=True):
            controls[pc].stall = stall
    prefix = _acyclic_prefix(cfg) if prefer_entry else None
    _repair_paths(cross, controls, ceilings, prefix)
    if not cfg.linear or len(cfg.blocks) > 1:
        while True:
            gaps = list(claim_req_gaps(ops, cfg, controls))
            gaps.extend(scoreboard_hazards(ops, cfg, controls, model))
            gaps.extend(fixed_gaps(ops, cfg, controls, model))
            if not gaps:
                break
            _repair_paths(gaps, controls, ceilings, prefix)
    for op, control in zip(ops, controls, strict=True):
        fixed = PROFILE.fixed_control(op.name)
        control.yield_val = fixed[1] if fixed is not None else PROFILE.yield_for(control.stall)
        if control.batch_t or op.keep_group_for:
            control.yield_val = 0
