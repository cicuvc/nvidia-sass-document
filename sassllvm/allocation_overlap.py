"""Estimate read overlap in an independent, dense sm_120 FMA-Lite window.

This is a diagnostic for comparing physical assignments. The model was fit
to single-warp streams. It neither chooses registers nor proves a schedule.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from assembler.machine_ir import MachineFunction


_SOURCES = {"FFMA": ("Ra", "Rb", "Rc"), "FADD": ("Ra", "Rc"), "FMUL": ("Ra", "Rb")}


@dataclass(frozen=True)
class OverlapStep:
    pc: int
    slots: str  # Ra, Rb, Rc in order. E and O are even and odd. A dash means unused.
    cycles: int  # cumulative estimate including this instruction


@dataclass(frozen=True)
class ReadOverlap:
    instructions: tuple[OverlapStep, ...]
    even: int
    odd: int
    floor: int
    serial_cycles: int
    cycles: int

    @property
    def cycles_per_op(self) -> float:
        return self.cycles / len(self.instructions)


def _demands(window):
    inputs = set()
    writers = {}
    for pos, op in enumerate(window):
        op.check_scheduling_binding()
        pc = op.id
        expected = _SOURCES.get(op.opcode)
        if not expected or op.exec.literal is not True or op.partial:
            raise ValueError(f"i{pc} requires an unconditional FFMA, FADD or FMUL")
        ctrl = op.controls
        if (ctrl.get("stall") != 1 or ctrl.get("req_bits")
                or ctrl.get("wr_sb") != 7 or ctrl.get("rd_sb") != 7):
            raise ValueError(f"i{pc} requires stall 1 without scoreboards")
        if op.reuse_mask:
            raise ValueError(f"i{pc} has operand reuse")
        # Distinct physical GPRs avoid the separate broadcast and RZ paths.
        words = {next(iter(roles)): n for (file, n), roles in op.reads.items()
                 if file == "GPR" and n != 255 and len(roles) == 1}
        if words.keys() != set(expected) or len(op.reads) != len(expected):
            raise ValueError(f"i{pc} requires distinct scalar GPR inputs")
        inputs.update(words.values())
        if not writers.keys().isdisjoint(words.values()):
            raise ValueError(f"i{pc} reads a result written inside the window")
        for file, n in op.writes:
            if file != "GPR" or n in inputs:
                raise ValueError(f"i{pc} requires a destination separate from all inputs")
            if n in writers and pos - writers[n] < 16:
                raise ValueError(f"i{pc} repeats destination R{n} within 16 instructions")
            writers[n] = pos
        slots = "".join("EO"[words[s] & 1] if s in words else "-" for s in ("Ra", "Rb", "Rc"))
        yield pc, slots


def _estimate(demands):
    # Each parity serves one word per tick. Estimate availability separately
    # for each (bank, role) to account for consecutive uses of the same slot.
    available = {"E": [0, 0, 0], "O": [0, 0, 0]}
    ports = {"E": 0, "O": 0}
    total = {"E": 0, "O": 0}
    steps = []
    end = serial = 0
    previous_split = {}
    for pc, slots in demands:
        lanes = {bank: [i for i, b in enumerate(slots) if b == bank] for bank in ports}
        # Empirical lead of up to two ticks, bounded by one issue per tick.
        start = max(len(steps), end - 2)
        for bank, roles in lanes.items():
            total[bank] += len(roles)
            for ready in sorted(available[bank][i] for i in roles):
                ports[bank] = max(ports[bank], start, ready) + 1
        end = max(end + 1, *ports.values())
        serial += max(map(len, lanes.values()))
        # When two successive two-source instructions both split over the
        # two ports, a repeated role loses that bank's one-tick lead. For
        # example EO EO EE OO overlaps better than EO EO EO EE OO.
        split = lanes if all(len(group) == 1 for group in lanes.values()) else {}
        for bank, roles in lanes.items():
            early = len(roles) == 1 and not (split and roles == previous_split.get(bank))
            for i in roles:
                available[bank][i] = end - int(early)
        previous_split = split
        steps.append(OverlapStep(pc, slots, end))
    floor = max(len(steps), *total.values())
    return ReadOverlap(tuple(steps), total["E"], total["O"], floor, serial, end)


def evaluate_read_overlap(machine: MachineFunction, *, start: int = 0,
                          stop: int | None = None) -> ReadOverlap:
    """Compare one nonempty, contiguous slice of scheduled physical code.

    Use Python slice bounds in instruction units. The first inputs are
    assumed ready. Unsupported windows raise ValueError. See ALLOCATION.md
    for measurement conditions, accuracy and examples.
    """
    if stop is None:
        stop = len(machine.instructions)
    if (type(start) is not int or type(stop) is not int
            or not 0 <= start < stop <= len(machine.instructions)):
        raise ValueError("expected 0 <= start < stop <= instruction count")
    if machine.target != "sm120":
        raise ValueError("read overlap requires sm120")
    window = machine.instructions[start:stop]
    pcs = {op.id for op in window}
    if not any(pcs.issubset(block.instructions) for block in machine.blocks):
        raise ValueError("read overlap requires one basic block")
    if any(op.reuse_mask for op in machine.instructions[:start]):
        for mark in machine.plan_reuse(add=False).preserved:
            if mark.consumer in pcs:
                raise ValueError(f"i{mark.consumer} has incoming operand reuse")
    return _estimate(_demands(window))
