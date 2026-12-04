"""Synthesize and verify sm_120 control codes for an ordered SASS region."""
from .cfg_schedule import schedule_cfg, verify_controls
from .sass_cfg import control_flow, instruction_layout
from .operand import Sched
from .sass_dependencies import SUPPORTED, bind_instruction, dependency_graph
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
            if end <= i:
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
        for sb in (control.wr_sb, control.rd_sb):
            if sb != 7:
                claims[sb].append(j)


def _insert(source, offsets, brackets):
    pieces = []
    start = 0
    for offset, bracket in zip(offsets, brackets, strict=True):
        pieces.extend((source[start:offset], bracket))
        start = offset
    return ''.join(pieces) + source[start:]


def _prepare(source, unscheduled, indirect_targets):
    from . import _make_matcher_encoder
    from .arch import current

    if current().name != 'sm120':
        raise ValueError('automatic control codes currently require sm120')
    tokens = Lexer(source).tokenize()
    offsets = [t.col + 1 for t in tokens if t.type == 'SEMICOLON']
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
    for i, inst in enumerate(insts):
        if inst.mnemonic.upper() not in SUPPORTED:
            raise ValueError(f'instruction {i}: unsupported automatic scheduling for {inst.mnemonic}')
        result = matcher.match(inst)
        matches.append(result)
        ops.append(bind_instruction(inst, result, matcher.db, model))
    cfg = control_flow(insts, matches, labels, indirect_targets)
    return offsets, insts, encoder, matches, ops, cfg


def _encoded_controls(encoder, matches, controls):
    decoded = []
    for i, (result, c) in enumerate(zip(matches, controls, strict=True)):
        if c.batch_t:
            raise ValueError(f'instruction {i}: schedule verification currently requires batch/reuse bits zero')
        _, hi = encoder.encode(result, c)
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
        _, insts, encoder, matches, ops, cfg = _prepare(source, False, indirect_targets)
        controls = _encoded_controls(encoder, matches, [i.sched for i in insts])
        verify_controls(ops, cfg, controls, sm120_model())


def schedule_sass(source: str, *, arch: str | None = None, indirect_targets=None) -> str:
    """Fill controls. Indirect jump sites and destinations can be labels or real instruction indices."""
    from . import _using_arch

    with _using_arch(arch):
        offsets, _, encoder, matches, ops, cfg = _prepare(source, True, indirect_targets)
        model = sm120_model()
        controls = [Sched(stall=op.minimum) for op in ops]
        if cfg.linear and not any(op.name in ('LDGDEPBAR', 'LDGSTS') for op in ops):
            _scoreboards(ops, controls)
            edges = dependency_graph(ops, model)
            edges.extend(_scoreboard_gaps(ops, controls, model))
            for c, n in zip(controls, solve_stalls([op.minimum for op in ops], edges), strict=True):
                c.stall = n
        else:
            schedule_cfg(ops, cfg, controls, model)
        for c in controls:
            c.yield_val = int(c.stall >= 3)
        decoded = _encoded_controls(encoder, matches, controls)
        verify_controls(ops, cfg, decoded, model)
        brackets = []
        for c in decoded:
            req = ','.join(map(str, sorted(c.req_bits)))
            brackets.append(f'[{c.wr_sb}:{c.rd_sb}:{{{req}}}:{c.stall}:{c.yield_val}]')
        return _insert(source, offsets, brackets)
