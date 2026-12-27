"""Liveness and interference for selected SASS, after PHI elimination."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import combinations

from .model import Kernel, Reg


# R254 is excluded by several SM120 opcodes. RZ, PT, URZ are literals.
LIMITS = {"R": 254, "P": 7, "UR": 80}


class AllocationError(ValueError):
    """Invalid operand, binding or resource constraint."""


class LiveConflict(AllocationError):
    """A fixed binding would overwrite a value which is still needed."""

    def __init__(self, site: str, a: str, b: str, reason: str):
        self.site = site
        self.values = (a, b)
        super().__init__(f"{site}: {a} and {b} interfere ({reason})")


@dataclass
class Interference:
    regs: dict[str, Reg]  # one representative per group of tied values
    root: dict[str, str]
    pins: dict[str, int]
    edges: dict[str, set[str]]
    pressure: dict[str, int]
    peak_at: dict[str, str]
    peak_live: dict[str, tuple[str, ...]]
    entry_live: frozenset[str]


def _validate(kernel: Kernel) -> dict[str, str]:
    """Check references and combine the equalities imposed by tied operands."""
    parent = {}
    for v, reg in kernel.regs.items():
        widths = (1,) if reg.file == "P" else (1, 2, 4)
        if reg.file not in LIMITS or type(reg.width) is not int or reg.width not in widths:
            raise AllocationError(f"{v}: unsupported register class {reg.file} x {reg.width}")
        parent[v] = v

    def find(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    blocks = {b.id for b in kernel.blocks}
    if len(blocks) != len(kernel.blocks):
        raise AllocationError("duplicate basic block id")
    ids = set()
    for block in kernel.blocks:
        for target in block.successors:
            if target not in blocks:
                raise AllocationError(f"{block.id}: unknown successor {target}")
        for inst in block.instructions:
            if inst.id in ids:
                raise AllocationError(f"duplicate instruction id {inst.id}")
            ids.add(inst.id)
            if len(inst.defs) != len(set(inst.defs)):
                raise AllocationError(f"{inst.id}: duplicate output")
            for v in inst.defs + inst.uses:
                if v not in parent:
                    raise AllocationError(f"{inst.id}: undeclared register {v}")
            if inst.copy and (len(inst.defs) != 1 or len(inst.uses) != 1
                              or kernel.regs[inst.defs[0]] != kernel.regs[inst.uses[0]]):
                raise AllocationError(f"{inst.id}: copy requires one input and output of the same class")
            for d, u in inst.ties:
                if not (0 <= d < len(inst.defs) and 0 <= u < len(inst.uses)):
                    raise AllocationError(f"{inst.id}: invalid tie ({d}, {u})")
                a, b = inst.defs[d], inst.uses[u]
                if kernel.regs[a] != kernel.regs[b]:
                    raise AllocationError(f"{inst.id}: incompatible tie between {a} and {b}")
                parent[find(a)] = find(b)
    return {v: find(v) for v in parent}


def _live_out(kernel: Kernel) -> dict[str, set[str]]:
    """Backward fixed point, including self-edges, exits and empty blocks."""
    preds = defaultdict(set)
    uses, defs = {}, {}
    for block in kernel.blocks:
        use, defined = set(), set()
        for inst in block.instructions:
            use.update(set(inst.uses) - defined)
            defined.update(inst.defs)
        uses[block.id], defs[block.id] = use, defined
        for target in block.successors:
            preds[target].add(block.id)

    out = {b.id: set() for b in kernel.blocks}
    pending = deque(reversed(out))
    queued = set(out)
    while pending:
        name = pending.popleft()
        queued.remove(name)
        incoming = uses[name] | (out[name] - defs[name])
        for pred in preds[name]:
            if incoming <= out[pred]:
                continue
            out[pred].update(incoming)
            if pred not in queued:
                queued.add(pred)
                pending.append(pred)
    return out


def analyze(kernel: Kernel, pins: dict[str, int]) -> Interference:
    # Keep original names through liveness. Merging a tie before this point
    # would hide an input which is live past its destructive update.
    root = _validate(kernel)
    regs = {v: reg for v, reg in kernel.regs.items() if root[v] == v}
    fixed = {}
    for v, base in pins.items():
        if v not in root:
            raise AllocationError(f"pin for undeclared register {v}")
        r = root[v]
        if r in fixed and fixed[r] != base:
            raise AllocationError(f"{v}: inconsistent pins for tied register {r}")
        fixed[r] = base

    edges = {r: set() for r in regs}
    peak = dict.fromkeys(LIMITS, 0)
    where, witness = {}, {}

    def record(live, site):
        words = dict.fromkeys(LIMITS, 0)
        for v in live:
            reg = kernel.regs[v]
            words[reg.file] += reg.width
        for file, count in words.items():
            if count > peak[file]:
                peak[file] = count
                where[file] = site
                witness[file] = tuple(sorted(v for v in live if kernel.regs[v].file == file))

    def conflict(a, b, site):
        if a == b:
            return
        x, y = root[a], root[b]
        if regs[x].file != regs[y].file or y in edges[x]:
            return
        if x == y:
            raise LiveConflict(site, a, b, "tie needs a private input copy")
        if x in fixed and y in fixed:
            overlap = max(fixed[x], fixed[y])
            if overlap < min(fixed[x] + regs[x].width, fixed[y] + regs[y].width):
                raise LiveConflict(site, a, b, f"both pinned to {regs[x].file}{overlap}")
        edges[x].add(y)
        edges[y].add(x)

    live_out = _live_out(kernel)
    entry_live = frozenset()
    for block in kernel.blocks:
        live = live_out[block.id]
        for inst in reversed(block.instructions):
            # A dead output still overwrites its physical register. Every
            # output conflicts with every other output, dead or live.
            writes = live.union(inst.defs)
            for d in inst.defs:
                for v in writes:
                    conflict(d, v, inst.id)
            if inst.early:
                ties = {(inst.defs[d], inst.uses[u]) for d, u in inst.ties}
                for d in inst.defs:
                    for u in inst.uses:
                        if (d, u) not in ties:
                            conflict(d, u, inst.id)
                # The two sides of a tie share one physical range.
                writes.update(set(inst.uses) - {u for _, u in ties})
            record(writes, inst.id)
            live.difference_update(inst.defs)
            live.update(inst.uses)
        # Edges between live-ins need not have a defining instruction here.
        entry = block.instructions[0].id if block.instructions else block.id
        if block is kernel.blocks[0]:
            entry_live = frozenset(live)
        record(live, entry)
        for a, b in combinations(sorted(live), 2):
            conflict(a, b, entry)

    return Interference(regs, root, fixed, edges, peak, where, witness, entry_live)
