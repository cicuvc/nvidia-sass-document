"""Synthesize and verify sm_120 control codes for an ordered SASS region."""
from .cfg_schedule import claim_req_gaps, constant_load_waits, repair_controls, schedule_cfg, verify_controls
from .sass_cfg import control_flow, instruction_layout
from .sass_encoder import EncodeError
from .operand import Sched
from .pinned_schedule import parse_pins, schedule_pinned
from .sass_dependencies import MANUAL_PROTOCOL, SUPPORTED, bind_instruction, dependency_graph
from .sass_depcheck import RD_SCBD, RD_WR_SCBD, WR_SCBD
from .sass_latencies import sm120_model
from .sass_parser import Lexer, Parser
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
            choices = [sb for sb in range(6) if sb not in allocated]
            share = [sb for sb in choices if sb in active
                     and active[sb][0] == deadline and active[sb][1] < 63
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
    claims = [[] for _ in range(6)]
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
            if sb != 7:
                claims[sb].append(j)


def _insert(source, sites, brackets):
    pieces = []
    start = 0
    for (left, right), bracket in zip(sites, brackets, strict=True):
        pieces.extend((source[start:left], bracket))
        start = right
    return ''.join(pieces) + source[start:]


def _prepare(source, unscheduled, indirect_targets):
    from . import _make_matcher_encoder
    from .arch import current

    if current().name != 'sm120':
        raise ValueError('automatic control codes currently require sm120')
    tokens = Lexer(source).tokenize()
    parser = Parser(tokens, unscheduled=unscheduled)
    if any(t.type == 'FN_DIRECTIVE' for t in tokens):
        parsed = parser.parse_kernel().instructions
        if any(t.type != 'NEWLINE' for t in parser.tokens[parser.pos:]):
            raise ValueError('expected exactly one kernel')
    else:
        parsed = parser.parse()
    insts, labels = instruction_layout(parsed)
    matcher, encoder = _make_matcher_encoder()
    model = sm120_model()
    matches, ops = [], []
    pins = [parse_pins(source[a:b], i) for i, (a, b) in enumerate(parser.control_sites)]
    for i, inst in enumerate(insts):
        name = inst.mnemonic.upper()
        if name in MANUAL_PROTOCOL:
            if unscheduled and not ({'wr_sb', 'rd_sb', 'req_bits'} & pins[i].keys()):
                raise ValueError(f'instruction {i} {name}: requires explicit scoreboard annotations for its memory protocol')
        elif name not in SUPPORTED:
            raise ValueError(f'instruction {i}: unsupported automatic scheduling for {inst.mnemonic}')
        result = matcher.match(inst)
        matches.append(result)
        ops.append(bind_instruction(inst, result, matcher.db, model))
    cfg = control_flow(insts, matches, labels, indirect_targets)
    return parser.control_sites, pins, insts, encoder, matches, ops, cfg


def _encoded_controls(encoder, matches, controls):
    decoded = []
    for i, (result, c) in enumerate(zip(matches, controls, strict=True)):
        if c.batch_t:
            raise ValueError(f'instruction {i}: schedule verification currently requires batch/reuse bits zero')
        try:
            _, hi = encoder.encode(result, c)
        except EncodeError as exc:
            raise ValueError(f"instruction {i} {result.variant['mnemonic']}: {exc}") from exc
        usched = hi >> 41 & 31
        actual = Sched(wr_sb=hi >> 46 & 7, rd_sb=hi >> 49 & 7,
                       req_bits={b for b in range(6) if hi & (1 << (52 + b))},
                       stall=usched & 15, yield_val=int(usched < 16))
        if actual != c:
            raise ValueError(f"instruction {i} {result.variant['mnemonic']} cannot encode control {c}")
        if not 1 <= actual.stall <= (15 if actual.yield_val else 11):
            raise ValueError(f'instruction {i}: unsupported timing code {usched}')
        decoded.append(actual)
    return decoded


def verify_sass(source: str, *, arch: str | None = None, indirect_targets=None) -> None:
    """Check encoded controls of a complete, explicitly scheduled sm_120 region."""
    from . import _using_arch

    with _using_arch(arch):
        _, _, insts, encoder, matches, ops, cfg = _prepare(source, False, indirect_targets)
        controls = _encoded_controls(encoder, matches, [i.sched for i in insts])
        verify_controls(ops, cfg, controls, sm120_model())


def _automatic_controls(ops, cfg, model):
    controls = [Sched(stall=op.minimum) for op in ops]
    if cfg.linear and not any(op.name in ('LDGDEPBAR', 'LDGSTS') for op in ops):
        _scoreboards(ops, controls)
        edges = dependency_graph(ops, model)
        edges.extend(Gap(*g.path, g.required, g.reason) for g in claim_req_gaps(cfg, controls))
        edges.extend(_scoreboard_gaps(ops, controls, model))
        for c, n in zip(controls, solve_stalls([op.minimum for op in ops], edges), strict=True):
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
    for c in controls:
        c.yield_val = int(c.stall >= 3)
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
    if not any(op.name in MANUAL_PROTOCOL for op in ops):
        try:
            candidate = _automatic_controls(ops, cfg, model)
            for c, p in zip(candidate, pins):
                for field, value in p.items():
                    setattr(c, field, value)
                if 'yield_val' not in p:
                    c.yield_val = int(c.stall >= 3)
            return checked(candidate)
        except ValueError:
            # A fixed mask or timing can require a different allocation.
            pass
    return checked(schedule_pinned(ops, cfg, pins, model))


def schedule_sass(source: str, *, arch: str | None = None, indirect_targets=None) -> str:
    """Fill missing controls on sm_120. A ? leaves a bracket field free."""
    from . import _using_arch

    with _using_arch(arch):
        sites, pins, _, encoder, matches, ops, cfg = _prepare(source, True, indirect_targets)
        model = sm120_model()
        decoded = _complete_controls(ops, cfg, pins, model, encoder, matches)
        brackets = []
        for i, ((left, right), p, c) in enumerate(zip(sites, pins, decoded, strict=True)):
            for field, value in p.items():
                if getattr(c, field) != value:
                    raise AssertionError(f'instruction {i}: solver changed pinned {field}')
            if left != right and '?' not in source[left:right]:
                brackets.append(source[left:right])
                continue
            req = ','.join(map(str, sorted(c.req_bits)))
            brackets.append(f'[{c.wr_sb}:{c.rd_sb}:{{{req}}}:{c.stall}:{c.yield_val}]')
        return _insert(source, sites, brackets)
