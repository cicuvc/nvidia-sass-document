"""Synthesize and verify sm_120 control codes for an ordered SASS region."""
from .cfg_schedule import claim_req_gaps, constant_load_waits, repair_controls, schedule_cfg, verify_controls
from .sass_cfg import control_flow
from .sass_encoder import EncodeError
from .operand import Sched
from .scheduling_profile import PROFILE
from .pinned_schedule import schedule_pinned
from .sass_dependencies import bind_instruction, dependency_graph
from .sass_depcheck import RD_SCBD, RD_WR_SCBD, WR_SCBD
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
        for field, regs, deadlines, eligible in (
            ('wr_sb', op.writes, next_access, op.cls in (WR_SCBD, RD_WR_SCBD)),
            ('rd_sb', op.reads, next_write, op.cls in (RD_SCBD, RD_WR_SCBD)),
        ):
            deadline = min((deadlines[r] for r in regs if r in deadlines), default=None)
            if eligible and deadline is not None:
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


def _bound_schedule(program, matcher, encoder, *, synthesize, indirect_targets, latency_profile=None):
    from .arch import current
    if current().name != 'sm120':
        raise ValueError('automatic control codes currently require sm120')
    model = model_for(matcher.db)
    if latency_profile is not None:
        model = model.with_raw_gap_rules(latency_profile, matcher.db)
    pins, ops = [], []
    for i, (inst, result) in enumerate(zip(program.instructions, program.matches, strict=True)):
        entry = program.sites.get(id(inst))
        # Builtin expansions carry explicit controls. Preserve them during legalization.
        pin = entry[1] if entry else vars(inst.sched).copy()
        pins.append(pin)
        op = bind_instruction(inst, result, matcher.db, model)
        if op.manual and synthesize and not ({'wr_sb', 'rd_sb', 'req_bits'} & pin.keys()):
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
    cfg = control_flow(program.instructions, program.matches, program.labels, indirect_targets)
    if synthesize:
        controls = _complete_controls(ops, cfg, pins, model, encoder, program.matches)
        for inst, pin, c in zip(program.instructions, pins, controls, strict=True):
            if any(getattr(c, k) != v for k, v in pin.items()):
                raise AssertionError('solver changed pinned controls')
            inst.sched = c
    else:
        controls = _encoded_controls(encoder, program.matches, [i.sched for i in program.instructions])
        verify_controls(ops, cfg, controls, model)


def _encoded_controls(encoder, matches, controls):
    decoded = []
    for i, (result, c) in enumerate(zip(matches, controls, strict=True)):
        if c.batch_t:
            raise ValueError(f'instruction {i}: schedule verification currently requires batch/reuse bits zero')
        try:
            lo, hi = encoder.encode(result, c)
        except EncodeError as exc:
            raise ValueError(f"instruction {i} {result.variant['mnemonic']}: {exc}") from exc
        word = hi << 64 | lo
        mask = PROFILE.field(word, 'req_bits')
        actual = Sched(wr_sb=PROFILE.field(word, 'wr_sb'), rd_sb=PROFILE.field(word, 'rd_sb'),
                       req_bits={b for b in PROFILE.boards if mask & (1 << b)},
                       stall=PROFILE.field(word, 'stall'), yield_val=1 - PROFILE.field(word, 'keep_group'))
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
                instruction_inputs=None, latency_profile=None) -> None:
    """Check encoded controls of a complete, explicitly scheduled sm_120 region."""
    from . import _using_arch, _prepare_program
    with _using_arch(arch):
        _prepare_program(source, verify=True, indirect_targets=indirect_targets,
                         instruction_inputs=instruction_inputs, latency_profile=latency_profile)


def _automatic_controls(ops, cfg, model):
    controls = [Sched(stall=op.minimum) for op in ops]
    if cfg.linear and not any(op.protocols & {'copy_commit', 'copy_issue', 'cache_invalidate'} for op in ops):
        _scoreboards(ops, controls)
        edges = dependency_graph(ops, model)
        edges.extend(Gap(g.path[0], g.path[-1], g.required, g.reason) for g in claim_req_gaps(ops, cfg, controls))
        edges.extend(_scoreboard_gaps(ops, controls, model))
        for c, n in zip(controls, solve_stalls([op.minimum for op in ops], edges, maximum=PROFILE.max_stall), strict=True):
            c.stall = n
    else:
        schedule_cfg(ops, cfg, controls, model)
    # Keep the existing path waits. Adding a direct read/write wait can
    # introduce a numeric SCOREBOARD gap; check it before encoding.
    added = False
    for hazard in constant_load_waits(ops, cfg, controls, model):
        controls[hazard.path[-1]].req_bits.add(hazard.sb)
        added = True
    if added:
        repair_controls(ops, cfg, controls, model)
    for op, c in zip(ops, controls, strict=True):
        fixed = PROFILE.fixed_control(op.name)
        if fixed is not None:
            c.stall, c.yield_val = fixed
        else:
            c.yield_val = PROFILE.yield_for(c.stall)
    return controls


def _complete_controls(ops, cfg, pins, model, encoder, matches):
    def checked(candidate):
        decoded = _encoded_controls(encoder, matches, candidate)
        verify_controls(ops, cfg, decoded, model)
        return decoded

    if not any(pins):
        return checked(_automatic_controls(ops, cfg, model))
    if all({'wr_sb', 'rd_sb', 'req_bits', 'stall', 'yield_val'} <= p.keys() for p in pins):
        return checked([Sched(**p) for p in pins])
    # Keep the normal allocator's coloring where the fixed fields permit it.
    # This avoids searching the rest of a large kernel for a local annotation.
    if not any(op.manual for op in ops):
        try:
            candidate = _automatic_controls(ops, cfg, model)
            for c, p in zip(candidate, pins):
                for field, value in p.items():
                    setattr(c, field, value)
                if 'yield_val' not in p:
                    c.yield_val = PROFILE.yield_for(c.stall)
            return checked(candidate)
        except ValueError:
            # A fixed mask or timing can require a different allocation.
            pass
    return checked(schedule_pinned(ops, cfg, pins, model))


def schedule_sass(source: str, *, arch: str | None = None, indirect_targets=None,
                  instruction_inputs=None, latency_profile=None) -> str:
    """Fill missing controls on sm_120. A ? leaves a bracket field free."""
    from . import _using_arch, _prepare_program
    with _using_arch(arch):
        program, _, _ = _prepare_program(source, auto_schedule=True, indirect_targets=indirect_targets,
                         instruction_inputs=instruction_inputs, latency_profile=latency_profile)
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
