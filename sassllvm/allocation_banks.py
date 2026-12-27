"""Static sm_120 read demand, in warp-wide rows per register bank.

See notes/sm120/gb202_compute_pipelines.md, "Register collection".
Each distinct GPR word needs one even- or odd-bank row. Repeated uses of a
word broadcast. The uniform file independently addresses one 4-word row.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from assembler.machine_ir import MachineFunction
    from assembler.reuse_planner import ReusePlan


@dataclass(frozen=True)
class ReadBanks:
    pc: int
    even: tuple[int, ...]
    odd: tuple[int, ...]
    cycles: int
    conflicts: int
    reused: tuple[int, ...]
    hot_cycles: int
    hot_conflicts: int
    uniform_rows: tuple[int, ...]


@dataclass(frozen=True)
class BankReport:
    instructions: tuple[ReadBanks, ...]
    cycles: int
    conflicts: int
    hot_cycles: int
    hot_conflicts: int
    peak: int
    uniform_conflicts: int


def _row(pc, words, reused, uniforms):
    even = tuple(sorted(n for n in words if not n & 1))
    odd = tuple(sorted(n for n in words if n & 1))
    cycles = max(len(even), len(odd))
    hot = max(len(set(even) - reused), len(set(odd) - reused))
    rows = tuple(sorted({n // 4 for n in uniforms}))
    return ReadBanks(pc, even, odd, cycles, max(0, cycles - 1),
                     tuple(sorted(reused)), hot, max(0, hot - 1), rows)


def _report(rows):
    rows = tuple(rows)
    return BankReport(rows, sum(r.cycles for r in rows), sum(r.conflicts for r in rows),
                      sum(r.hot_cycles for r in rows), sum(r.hot_conflicts for r in rows),
                      max((r.cycles for r in rows), default=0),
                      sum(max(0, len(r.uniform_rows) - 1) for r in rows))


def evaluate_banks(machine: MachineFunction, *, reuse_plan: ReusePlan | None = None) -> BankReport:
    """Estimate collection clocks and extra clocks beyond the first per PC.

    Cold counts all statically addressed reads. Hot assumes that proven
    producer-side reuse marks actually hit. An unmarked read of the same
    word in another slot still costs a row. Totals visit each PC once and
    exclude stalls, issue limits, execution frequency and cache displacement.
    An existing plan for this function avoids repeating the reuse analysis.
    """
    covered = defaultdict(set)
    if reuse_plan is None and any(inst.reuse_mask for inst in machine.instructions):
        reuse_plan = machine.plan_reuse(add=False)
    if reuse_plan is not None:
        marks = reuse_plan.preserved
        # A plan has two views. Only the rewritten machine contains additions.
        if machine is reuse_plan.function:
            marks += reuse_plan.added
        for mark in marks:
            if mark.consumer is not None:
                for word in mark.registers:
                    covered[mark.consumer, word].add(mark.slot)

    rows = []
    for inst in machine.instructions:
        words, reused, uniforms = set(), set(), set()
        for word, slots in inst.data_reads.items():
            file, n = word
            if file == "GPR" and n != 255:
                words.add(n)
                if slots and slots <= covered.get((inst.id, word), set()):
                    reused.add(n)
            elif file == "UGPR" and n != 255:
                uniforms.add(n)
        rows.append(_row(inst.id, words, reused, uniforms))
    return _report(rows)
