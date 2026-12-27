"""Optional sm_120 tie-break for dense writes overlapping a hot scalar LDG.

See ALLOCATION.md and notes/sm120/rf_writeback_conflict.md. The observed
delay depends on load completion time and issue density.
"""
from __future__ import annotations

from dataclasses import dataclass

import assembler
from assembler.machine_ir import MachineFunction
from assembler.sass_encoder import EncodeError

from .allocation_banks import BankReport, evaluate_banks
from .model import Reg
from .padding import schedule
from .render import render


# One opposite-bank destination at any of positions 28 through 32
# relieved the delay in the 40-slot probes, on either LDG parity.
_FIRST, _LAST, _LIMIT = 28, 32, 64
_FAST = {"FFMA", "FADD", "FMUL", "IADD", "MOV", "MOV32I"}
_ASSUMPTION = ("Assumes a hot LDG.32 and 32–64 dense scalar issue slots before its first "
               "waiting consumer. Conflicts count same-bank writes filling slots 28–32.")


@dataclass(frozen=True)
class WritebackWindow:
    load_pc: int
    load_register: int
    bank: int
    consumer_pc: int
    writers: tuple[tuple[int, int], ...]  # (physical PC, GPR number)
    matching: int
    conflict: bool


@dataclass(frozen=True)
class WritebackReport:
    assumption: str
    windows: tuple[WritebackWindow, ...]
    conflicts: int
    peak: int  # largest number of matching writes in a five-slot window


def _dest(op):
    if len(op.writes) != 1 or op.partial or op.exec.literal is not True:
        return None
    file, word = next(iter(op.writes))
    return word if file == "GPR" else None


def _window(instructions, pcs, banks):
    load = instructions[pcs[0]]
    rd = _dest(load)
    sb = load.controls.get("wr_sb", 7)
    if rd is None or sb >= 6 or load.controls.get("stall") != 1:
        return None
    target = ("GPR", rd)
    writers, started = [], False
    for offset, pc in enumerate(pcs[1:], 1):
        op = instructions[pc]
        controls = op.controls
        if sb in controls.get("req_bits", ()):
            if (offset <= _LAST or target not in op.reads
                    or op.exec.literal is not True or len(writers) != _LAST - _FIRST + 1):
                return None
            matching = sum((word & 1) == (rd & 1) for _, word in writers)
            return WritebackWindow(load.id, rd, rd & 1, pc, tuple(writers),
                                   matching, matching == len(writers))
        if (controls.get("stall") != 1 or controls.get("req_bits") or target in op.reads
                or target in op.writes or controls.get("wr_sb") != 7 or controls.get("rd_sb") != 7):
            return None
        if not started and op.opcode == "NOP":
            continue
        word = _dest(op)
        if word is None or op.opcode not in _FAST or any(f != "GPR" for f, _ in op.reads):
            return None
        # The first FFMA can fill the operand cache. A recurring read
        # conflict slows issue enough to leave holes for the load.
        demand = banks.instructions[pc]
        if demand.hot_conflicts and (started or op.opcode != "FFMA"
                                     or not op.reuse_slots or demand.hot_conflicts > 1):
            return None
        started = True
        if _FIRST <= offset <= _LAST:
            writers.append((pc, word))
    return None


def evaluate_writeback(machine: MachineFunction, *, banks: BankReport | None = None) -> WritebackReport:
    """Flag measured hot-return patterns in a scheduled physical function.

    The count is per static load. It does not estimate dynamic cache hit
    rates, frequency, or elapsed clocks. Unscheduled loads are skipped.
    """
    windows = []
    for block in machine.blocks:
        pcs = block.instructions
        for pos, pc in enumerate(pcs):
            if len(pcs) - pos < _LAST + 2:
                break
            op = machine.instructions[pc]
            if op.opcode not in ("LDG.E", "LDG.E.32") or not op.controls:
                continue
            if banks is None:
                banks = evaluate_banks(machine)
            window = _window(machine.instructions, pcs[pos:pos + _LIMIT + 2], banks)
            if window is not None:
                windows.append(window)
    return WritebackReport(_ASSUMPTION, tuple(windows), sum(w.conflict for w in windows),
                           max((w.matching for w in windows), default=0))


@dataclass
class _Snapshot:
    ids: tuple[str, ...]
    machine: MachineFunction
    links: tuple
    banks: BankReport
    report: WritebackReport


def _observe(kernel, graph, colors, reuse, required, timing, frame_size):
    """Use the same complete scheduler, including padding and required marks."""
    policy, profile = timing
    try:
        source, ids = render(kernel, graph.bindings(colors), frame_size=frame_size)
        _, ids, machine, _ = schedule(source, ids, {i.id for i in kernel.instructions},
                                      required, reuse=reuse, policy=policy, profile=profile)
        plan = machine.plan_reuse(add=False)
    except (SyntaxError, assembler.MatchError, EncodeError, ValueError):
        # Leave diagnostics, including unsatisfied mandatory reuse, to
        # the normal compile path. An optional tie-break must not mask them.
        return None
    links = tuple((m.producer, m.slot, m.consumer) for m in plan.preserved)
    banks = evaluate_banks(machine, reuse_plan=plan)
    return _Snapshot(ids, machine, links, banks, evaluate_writeback(machine, banks=banks))


def _improves(before, after):
    if after is None or after.ids != before.ids or after.links != before.links:
        return False
    if after.report.conflicts >= before.report.conflicts:
        return False
    windows = {(w.load_pc, w.consumer_pc): w.matching for w in before.report.windows}
    if (len(after.report.windows) != len(windows)
            or any(w.matching > windows.get((w.load_pc, w.consumer_pc), -1)
                   for w in after.report.windows)):
        return False
    for a, b in zip(before.machine.instructions, after.machine.instructions, strict=True):
        if a.opcode != b.opcode or a.controls != b.controls or a.reuse_slots != b.reuse_slots:
            return False
    return all(b.cycles <= a.cycles and b.hot_cycles <= a.hot_cycles
               for a, b in zip(before.banks.instructions, after.banks.instructions, strict=True))


def _candidates(sites, graph, colors, domains, snapshot):
    """Try just one free opposite-bank register per movable scalar."""
    end = max((colors[v] + reg.width for v, reg in graph.regs.items() if reg.file == "R"), default=0)
    even = sum(1 << n for n in range(0, end, 2))
    seen = set()
    for w in snapshot.report.windows:
        if not w.conflict:
            continue
        for pc, word in ((w.load_pc, w.load_register), *w.writers):
            inst = sites.get(snapshot.ids[pc])
            if (inst is None or len(inst.defs) != 1 or inst.effect == "inline"
                    or inst.ties or inst.copy or inst.word_copies or ";" in inst.text):
                continue
            v = graph.root[inst.defs[0]]
            if (v in seen or v in graph.pins or graph.regs[v] != Reg() or colors[v] != word):
                continue
            seen.add(v)
            allowed = domains[v] & ((1 << end) - 1) & (even if word & 1 else ~even)
            for n in graph.edges[v]:
                allowed &= ~(((1 << graph.regs[n].width) - 1) << colors[n])
            if allowed:
                neighbor = word ^ 1
                new = neighbor if allowed & (1 << neighbor) else (allowed & -allowed).bit_length() - 1
                yield v, new


def improve(kernel, graph, colors, domains, reuse, required, timing, frame_size):
    """Keep the original read score and controls or abandon the proposal."""
    sites = {inst.id: inst for inst in kernel.instructions}
    if not any("LDG.E" in inst.text for inst in sites.values()):
        empty = WritebackReport(_ASSUMPTION, (), 0, 0)
        return colors, empty, empty, None

    def observe(candidate):
        return _observe(kernel, graph, candidate, reuse, required or {}, timing, frame_size)

    first = current = observe(colors)
    if first is None:
        return colors, None, None, None
    # Bound full scheduling attempts, including failed proposals, for
    # long kernels with many potential return windows.
    trials = 0
    while current.report.conflicts and trials < 8:
        for name, base in _candidates(sites, graph, colors, domains, current):
            trials += 1
            proposal = colors | {name: base}
            candidate = observe(proposal)
            if _improves(current, candidate):
                colors, current = proposal, candidate
                break
            if trials >= 8:
                break
        else:
            break
    return colors, first.report, current.report, current.banks
