"""Synthesize and verify sm_120 control codes for an ordered SASS region."""
import os
import sys
from .cfg_schedule import claim_req_gaps, event_fields, repair_controls, schedule_cfg, verify_controls
from .sass_cfg import machine_control_flow
from .sass_encoder import EncodeError
from .operand import Sched
from .scheduling_profile import PROFILE
from .scoreboard_streams import check_owners
from .pinned_schedule import schedule_pinned
from .sass_dependencies import machine_operation, dependency_graph
from .sass_latencies import model_for
from .stall_solver import Gap, solve_stalls


def _scoreboards(ops, sched):
    events = [[] for _ in ops]
    next_access = {}
    next_write = {}
    for i in reversed(range(len(ops))):
        op = ops[i]
        # Conservatively protect every source on an instruction supporting
        # late read release. A claim is needed only if a later writer exists.
        for field, regs in event_fields(op):
            deadlines = next_access if field == 'wr_sb' else next_write
            deadline = min((deadlines[r] for r in regs if r in deadlines), default=None)
            if deadline is not None:
                events[i].append((field, deadline))
        for reg in op.writes:
            next_write[reg] = i
        for reg in op.reads.keys() | op.writes.keys():
            next_access[reg] = i

    # A group holds claims with one first-conflict deadline. Reuse it for
    # co-consumed results. At capacity, drain the nearest deadline early.
    active = {}
    for i, claims in enumerate(events):
        control = sched[i]
        for sb, (end, count, guarded) in list(active.items()):
            if end > i and sb in ops[i].depbar_drains:
                del active[sb]
            elif end <= i:
                control.req_bits.add(sb)
                if not ops[i].guarded:
                    del active[sb]
        allocated = set()
        for field, deadline in claims:
            choices = [sb for sb in PROFILE.order if sb not in allocated]
            share = [sb for sb in choices if sb in active
                     and active[sb][0] == deadline and active[sb][1] < PROFILE.capacity
                     and not active[sb][2] and not ops[i].guarded]
            free = [sb for sb in choices if sb not in active]
            if share:
                sb = share[0]
            elif free:
                sb = free[0]
            else:
                sb = min(choices, key=lambda b: active[b][0])
                control.req_bits.add(sb)
                old_end, _, _ = active.pop(sb)
                # A masked-off wait/claim may leave the previous event live.
                # Repeat its wait until an unconditional instruction drains it.
                if ops[i].guarded:
                    deadline = min(deadline, old_end)
            count = active.get(sb, (deadline, 0, False))[1]
            active[sb] = (deadline, count + 1, ops[i].guarded)
            allocated.add(sb)
            setattr(control, field, sb)


def _scoreboard_gaps(ops, controls, model):
    # Allocation decides which instructions actually use the same sBoard.
    # A numeric table cell is an issue gap in addition to the dynamic wait.
    claims = [[] for _ in PROFILE.boards]
    for j, (op, control) in enumerate(zip(ops, controls, strict=True)):
        for sb in control.req_bits:
            for i in claims[sb]:
                producer = ops[i]
                gap = model.gap('TRUE', 'SCOREBOARD',
                                (producer.name, 'sBoard', producer.conditions),
                                (op.name, 'sBoard', op.conditions))
                if gap:
                    yield Gap(i, j, gap, f'TRUE(SCOREBOARD[SB{sb}]) {producer.name} -> {op.name}')
            if not op.guarded:
                claims[sb].clear()
        for sb in op.depbar_drains:
            claims[sb].clear()
        for sb in (control.wr_sb, control.rd_sb):
            if sb != PROFILE.none:
                claims[sb].append(j)


def _insert(source, sites, brackets):
    pieces = []
    start = 0
    for (left, right), bracket in zip(sites, brackets, strict=True):
        pieces.extend((source[start:left], bracket))
        start = right
    return ''.join(pieces) + source[start:]


def _bound_schedule(program, matcher, *, synthesize, indirect_targets,
                    indirect_policy, latency_profile=None):
    from .arch import current
    if current().name != 'sm120':
        raise ValueError('automatic control codes currently require sm120')
    from .machine_ir import lower_bound_program
    function = lower_bound_program(program, matcher.db, indirect_targets=indirect_targets)
    controls = machine_controls(function, synthesize=synthesize, indirect_policy=indirect_policy,
                                latency_profile=latency_profile)
    if synthesize:
        for inst, control in zip(program.instructions, controls, strict=True):
            inst.sched = control


def machine_controls(function, *, synthesize, indirect_policy, latency_profile, owners=None):
    from .catalog_v2 import sm120_backend
    if function.target != "sm120":
        raise ValueError("automatic control codes currently require sm120")
    matcher, encoder = sm120_backend()
    model = model_for(matcher.db)
    if latency_profile is not None:
        model = model.with_raw_gap_rules(latency_profile, matcher.db)
    cfg = machine_control_flow(function, indirect_policy)
    matches = list(function._matches())
    pins, ops, required = [], [], []
    all_boards = frozenset(PROFILE.boards)
    for i, (inst, match) in enumerate(zip(function.instructions, matches, strict=True)):
        if 'dynamic_register_range' in inst.missing:
            raise ValueError(f'instruction {i} {inst.mnemonic}: indexed register footprint requires dynamic_register_range')
        pin = dict(inst.pins)
        floor = all_boards if i in cfg.drains else inst.required_waits
        if not inst.required_waits <= all_boards or not floor <= pin.get('req_bits', floor) <= all_boards:
            raise ValueError(f'instruction {i}: required waits conflict with scoreboard domain or pinned mask')
        # A nonzero sixth field can select a mode even when yield is a hole
        # (e.g. NOP batch 1 needs END_GROUP, whereas FFMA reuse needs WAIT).
        if pin.get('batch_t') and 'yield_val' not in pin:
            bits = pin['batch_t']
            slots = inst.opex_reuse_slots
            reuse = sorted(slot for slot, bit in slots if bits & bit)
            batch = 0 if slots else bits
            modes = {int(row['mode'] != 'wait') for row in inst.description['controls']['domain']
                     if row['mode'] != 'drain' and batch in row['batch'] and reuse in row['reuse']}
            if len(modes) == 1:
                pin['yield_val'], = modes
        required.append(floor)
        pins.append(pin)
        op = machine_operation(inst, match, model)
        if op.manual and synthesize and not floor and not ({'wr_sb', 'rd_sb', 'req_bits'} & pin.keys()):
            raise ValueError(f'instruction {i} {op.name}: requires explicit scoreboard annotations for its memory protocol')
        fixed = PROFILE.fixed_control(op.name)
        if fixed is not None:
            stall, yield_val = fixed
            if (('stall' in pin and pin['stall'] != stall) or
                    ('yield_val' in pin and pin['yield_val'] != yield_val)):
                raise ValueError(f'instruction {i} {op.name}: fixed control requires '
                                 f'stall={stall} yield={yield_val}')
            pin['stall'] = stall
            pin['yield_val'] = yield_val
        ops.append(op)
    if synthesize:
        controls = _complete_controls(ops, cfg, pins, model, encoder, matches, required, owners)
    else:
        controls = _encoded_controls(encoder, matches, [i.complete_controls() for i in function.instructions])
        verify_controls(ops, cfg, controls, model)
    for i, (pin, c) in enumerate(zip(pins, controls, strict=True)):
        if not required[i] <= c.req_bits or any(getattr(c, k) != v for k, v in pin.items()):
            raise ValueError(f'instruction {i}: controls disagree with pinned fields')
    return controls


def _encoded_controls(encoder, matches, controls):
    decoded = []
    for i, (result, c) in enumerate(zip(matches, controls, strict=True)):
        try:
            lo, hi = encoder.encode(result, c)
        except EncodeError as exc:
            raise ValueError(f"instruction {i} {result.variant['mnemonic']}: {exc}") from exc
        word = hi << 64 | lo
        mask = PROFILE.field(word, 'req_bits')
        actual = Sched(wr_sb=PROFILE.field(word, 'wr_sb'), rd_sb=PROFILE.field(word, 'rd_sb'),
                       req_bits={b for b in PROFILE.boards if mask & (1 << b)},
                       stall=PROFILE.field(word, 'stall'), yield_val=1 - PROFILE.field(word, 'keep_group'),
                       batch_t=(word >> 122) & 0x7)
        if actual != c:
            raise ValueError(f"instruction {i} {result.variant['mnemonic']} cannot encode control {c}")
        if actual.stall == 0:
            if actual.yield_val != 1:
                raise ValueError(f'instruction {i}: stall 0 must encode DRAIN with yield=1')
        elif not 1 <= actual.stall <= (PROFILE.max_stall if actual.yield_val else PROFILE.max_wait):
            raise ValueError(f'instruction {i}: unsupported stall/yield {actual.stall}/{actual.yield_val}')
        decoded.append(actual)
    return decoded


def verify_sass(source: str, *, arch: str | None = None, indirect_targets=None,
                indirect_policy="require", instruction_inputs=None,
                latency_profile=None) -> None:
    """Check encoded controls of a complete, explicitly scheduled sm_120 region."""
    from . import _using_arch, _prepare_program
    with _using_arch(arch):
        _prepare_program(source, verify=True, indirect_targets=indirect_targets,
                         indirect_policy=indirect_policy,
                         instruction_inputs=instruction_inputs,
                         latency_profile=latency_profile)


def _automatic_controls(ops, cfg, model):
    controls = [Sched(stall=op.minimum) for op in ops]
    group_ops = {name for group in PROFILE.async_groups for name in group.issue | group.commit}
    if cfg.linear and not any(op.effects.requires or op.name in group_ops for op in ops):
        _scoreboards(ops, controls)
        edges = dependency_graph(ops, model)
        edges.extend(Gap(g.path[0], g.path[-1], g.required, g.reason) for g in claim_req_gaps(ops, cfg, controls))
        edges.extend(_scoreboard_gaps(ops, controls, model))
        for c, n in zip(controls, solve_stalls([op.minimum for op in ops], edges, maximum=PROFILE.max_stall), strict=True):
            c.stall = n
        if any(op.effects.result_wait == 'first_access' for op in ops):
            repair_controls(ops, cfg, controls, model)
    else:
        schedule_cfg(ops, cfg, controls, model)
    for op, c in zip(ops, controls, strict=True):
        fixed = PROFILE.fixed_control(op.name)
        if fixed is not None:
            c.stall, c.yield_val = fixed
        else:
            c.yield_val = PROFILE.yield_for(c.stall)
    return controls


def _complete_controls(ops, cfg, pins, model, encoder, matches, required, owners):
    def checked(candidate):
        if owners:
            check_owners(candidate, owners)
        decoded = _encoded_controls(encoder, matches, candidate)
        verify_controls(ops, cfg, decoded, model)
        return decoded

    if not any(pins) and not any(required):
        return checked(_automatic_controls(ops, cfg, model))
    if all({'wr_sb', 'rd_sb', 'req_bits', 'stall', 'yield_val'} <= p.keys() for p in pins):
        return checked([Sched(**p) for p in pins])
    # Keep the normal allocator's coloring where the fixed fields permit it.
    # This avoids searching the rest of a large kernel for a local annotation.
    candidate = None
    try:
        candidate = _automatic_controls(ops, cfg, model)
        for c, p, floor in zip(candidate, pins, required, strict=True):
            for field, value in p.items():
                setattr(c, field, value)
            c.req_bits = set(c.req_bits) | floor
            if 'yield_val' not in p:
                c.yield_val = PROFILE.yield_for(c.stall)
        return checked(candidate)
    except ValueError as exc:
        if os.environ.get("SASS_SCHED_TRACE") == "1":
            print(f"sched: automatic controls failed, trying pinned search: {exc}",
                  file=sys.stderr, flush=True)
        # A fixed mask or timing can require a different allocation.
        pass
    # A large partially pinned CFG often admits the first legal color in
    # every domain. Verify that joint choice, then restart from the original
    # pins if choices on different paths conflict.
    try:
        return checked(schedule_pinned(ops, cfg, pins, model, batch_claims=True, required=required, reserved=owners))
    except ValueError:
        pass
    return checked(schedule_pinned(ops, cfg, pins, model, seed=candidate, required=required, reserved=owners))


def schedule_sass(source: str, *, arch: str | None = None, indirect_targets=None,
                  indirect_policy="require", instruction_inputs=None,
                  latency_profile=None) -> str:
    """Fill missing controls on sm_120. A ? leaves a bracket field free."""
    from . import _using_arch, _prepare_program
    with _using_arch(arch):
        program, _, _ = _prepare_program(source, auto_schedule=True, indirect_targets=indirect_targets,
                         indirect_policy=indirect_policy,
                         instruction_inputs=instruction_inputs,
                         latency_profile=latency_profile)
        edits = list(program.replacements)
        for inst in program.instructions:
            entry = program.sites.get(id(inst))
            if entry is None:
                continue
            site, _ = entry
            left, right = site
            if left != right and '?' not in source[left:right]:
                continue
            c = inst.sched
            req = ','.join(map(str, sorted(c.req_bits)))
            edits.append((site, f'[{c.wr_sb}:{c.rd_sb}:{{{req}}}:{c.stall}:{c.yield_val}]'))
        return _insert(source, *zip(*sorted(edits))) if edits else source
