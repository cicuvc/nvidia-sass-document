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


class RegisterPressureError(AllocationError):
    """Allocation failed in a particular register file."""

    def __init__(self, file: str, values: tuple[str, ...], message: str):
        self.file = file
        self.values = values
        super().__init__(message)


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
    overfull: dict[str, list[tuple[int, frozenset[str]]]]
    offsets: dict[str, int]  # scalar, subtuple and in-place tuple storage offsets

    def bindings(self, colors):
        return {v: colors[r] + self.offsets.get(v, 0) for v, r in self.root.items()}


def _identity_copy(inst, reg):
    """Only a proven whole-register identity may disappear or share storage."""
    if inst.effect != "pure" or inst.word_copies or inst.ties:
        return False
    text = "".join(inst.text.upper().split()).rstrip(";")
    if reg.file == "P":
        return text == "PLOP3.LUT$0,$1,PT,PT,0XF0"
    if reg == Reg("UR", 2) and text == "UMOV.64$0,$1":
        return True
    op = "UMOV" if reg.file == "UR" else "MOV"
    if reg.width == 1:
        return text == op + "$0,$1"
    return text == ";".join(f"{op}${{0:{w}}},${{1:{w}}}" for w in range(reg.width))


def tie_roots(kernel: Kernel) -> dict[str, str]:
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
            if inst.copy and not _identity_copy(inst, kernel.regs[inst.defs[0]]):
                raise AllocationError(f"{inst.id}: invalid identity copy")
            for d, u in inst.ties:
                if not (type(d) is int and type(u) is int
                        and 0 <= d < len(inst.defs) and 0 <= u < len(inst.uses)):
                    raise AllocationError(f"{inst.id}: invalid tie ({d}, {u})")
                a, b = inst.defs[d], inst.uses[u]
                if kernel.regs[a] != kernel.regs[b]:
                    raise AllocationError(f"{inst.id}: incompatible tie between {a} and {b}")
                parent[find(a)] = find(b)
    return {v: find(v) for v in parent}


def live_out(kernel: Kernel) -> dict[str, set[str]]:
    """Map each block ID to the original names live across its exit.

    The backward fixed point handles self-edges, exits and empty blocks.
    Callers may update the returned sets as they traverse each block.
    """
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


def analyze(kernel: Kernel, pins: dict[str, int], *, available=None, splittable=(),
            storage_aliases=None) -> Interference:
    # Keep original names through liveness. Merging a tie before this point
    # would hide an input which is live past its destructive update.
    root = tie_roots(kernel)
    offsets, groups = {}, set()
    # An in-place PACK has the same width as its parent. Keep it in
    # word_aliases because its result can differ from the original bits.
    packed = ({inst.defs[0] for inst in kernel.instructions if len(inst.word_copies) > 1}
              if storage_aliases else set())
    for member, (parent, offset) in (storage_aliases or {}).items():
        root[member] = parent
        if kernel.regs[member] != kernel.regs[parent] or member in packed:
            offsets[member] = offset
        groups.add(parent)
    regs = {v: reg for v, reg in kernel.regs.items() if root[v] == v}
    fixed = {}
    for v, base in pins.items():
        if v not in root:
            raise AllocationError(f"pin for undeclared register {v}")
        r = root[v]
        base -= offsets.get(v, 0)
        if r in fixed and fixed[r] != base:
            raise AllocationError(f"{v}: inconsistent pins for tied register {r}")
        fixed[r] = base

    edges = {r: set() for r in regs}
    peak = dict.fromkeys(LIMITS, 0)
    where, witness = {}, {}
    overfull = {f: [] for f in LIMITS}
    impossible = set()
    constrained = set(fixed) | {r for v, r in root.items() if v != r}

    def record(site):
        for file, count in words.items():
            if count > peak[file]:
                peak[file] = count
                where[file] = site
                witness[file] = frozenset(live[file])
            if available is None or count <= available[file]:
                active.discard(file)
            elif file not in splittable:
                # Still report the exact peak and check hard constraints,
                # but avoid constructing a graph that can never be colored.
                impossible.add(file)
            elif file not in active:
                active.add(file)
                overfull[file].append((count, frozenset(live[file])))
            elif count > overfull[file][-1][0]:
                overfull[file][-1] = (count, frozenset(live[file]))

    def add(v):
        reg = kernel.regs[v]
        if v not in live[reg.file]:
            live[reg.file].add(v)
            if groups and root[v] in groups:
                # A group occupies one range from its first live member
                # until its last, including every lane of an aligned tuple.
                refs[root[v]] += 1
                if refs[root[v]] > 1:
                    return
                reg = regs[root[v]]
            words[reg.file] += reg.width

    def remove(v):
        reg = kernel.regs[v]
        live[reg.file].remove(v)
        if groups and root[v] in groups:
            refs[root[v]] -= 1
            if refs[root[v]]:
                return
            reg = regs[root[v]]
        words[reg.file] -= reg.width

    def conflict(a, b, site):
        if a == b:
            return
        x, y = root[a], root[b]
        if regs[x].file != regs[y].file or y in edges[x]:
            return
        if x == y:
            if x in groups:
                return  # the storage proposal checked the intra-group overlap
            raise LiveConflict(site, a, b, "tie needs a private input copy")
        if x in fixed and y in fixed:
            overlap = max(fixed[x], fixed[y])
            if overlap < min(fixed[x] + regs[x].width, fixed[y] + regs[y].width):
                raise LiveConflict(site, a, b, f"both pinned to {regs[x].file}{overlap}")
        if not impossible:
            edges[x].add(y)
            edges[y].add(x)

    outgoing = live_out(kernel)
    entry_live = frozenset()
    for block in kernel.blocks:
        active = set()
        refs = defaultdict(int)
        words = dict.fromkeys(LIMITS, 0)
        live = {f: set() for f in LIMITS}
        for v in outgoing[block.id]:
            add(v)
        for inst in reversed(block.instructions):
            # A dead output still overwrites its physical register. Every
            # output conflicts with every other output, dead or live.
            for d in inst.defs:
                add(d)
            if inst.early:
                # Tied inputs are represented by their outputs. An input
                # genuinely live across the instruction is already in live.
                for u in set(inst.uses) - {inst.uses[k] for _, k in inst.ties}:
                    add(u)
            record(inst.id)
            for d in inst.defs:
                fixed_or_tied = root[d] in constrained
                if impossible and not fixed_or_tied:
                    continue
                values = live[kernel.regs[d].file]
                for v in sorted(values) if fixed_or_tied else values:
                    conflict(d, v, inst.id)
            for d in inst.defs:
                remove(d)
            for u in inst.uses:
                add(u)
        # Edges between live-ins need not have a defining instruction here.
        entry = block.instructions[0].id if block.instructions else block.id
        if block is kernel.blocks[0]:
            entry_live = frozenset().union(*live.values())
        record(entry)
        for values in live.values():
            relevant = sorted(v for v in values if not impossible or root[v] in constrained)
            for a, b in combinations(relevant, 2):
                conflict(a, b, entry)

    witness = {f: tuple(sorted(values)) for f, values in witness.items()}
    if impossible:
        file = next(f for f in LIMITS if f in impossible)
        raise RegisterPressureError(
            file, witness[file], f"{where[file]}: {file} pressure requires {peak[file]} words, "
            f"only {available[file]} available")
    return Interference(regs, root, fixed, edges, peak, where, witness, entry_live,
                        overfull, offsets)
