"""Split GPR live ranges by rematerializing values or spilling into local memory."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace

from .allocation_analysis import AllocationError, Interference
from .model import Inst, Kernel, Reg


def _fresh(names: set[str], preferred: str) -> str:
    name, suffix = preferred, 0
    while name in names:
        suffix += 1
        name = f"{preferred}.{suffix}"
    names.add(name)
    return name


def _check_stack_ownership(kernel):
    # A generic address or a caller-supplied local-memory operation could
    # alias a spill. There is no stack-slot protocol with inline SASS yet.
    for inst in kernel.instructions:
        for part in inst.text.split(";"):
            words = part.split()
            if words and words[0].startswith("@"):
                words = words[1:]
            if not words:
                continue
            op = words[0].split(".")[0].upper()
            if op in {"LDL", "STL", "LD", "ST", "GETLMEMBASE", "SETLMEMBASE", "CALL", "RET"}:
                raise AllocationError(f"{inst.id}: cannot share the local spill frame with {op}")


class SplitPlan:
    """Rebuild from the original stream after each explicit pressure failure.

    Every rewrite retires at least one original live range. Reloads and
    short-lived replacements are never themselves spill candidates.
    """

    def __init__(self, kernel: Kernel, graph: Interference, *, rematerialize: bool, spill: bool):
        self.kernel, self.graph = kernel, graph
        self.spills: dict[str, int] = {}  # signed byte displacement from c[0][0x37c]
        self.rematerialized: dict[str, Inst] = {}
        self.frame_size = 0
        definitions = defaultdict(list)
        self.uses = Counter()
        excluded = set(graph.pins) | graph.entry_live
        for inst in kernel.instructions:
            for d, u in inst.ties:
                excluded.update((inst.defs[d], inst.uses[u]))
            for v in inst.defs:
                definitions[v].append(inst)
            self.uses.update(set(inst.uses))
        self.recipes, self.candidates = {}, set()
        for v in (definitions.keys() & self.uses.keys()) - excluded:
            defs = definitions[v]
            if kernel.regs[v].file != "R" or any(i.effect == "branch" for i in defs):
                continue
            recipe = defs[0]
            if (rematerialize and len(defs) == 1 and recipe.remat and not recipe.uses
                    and recipe.defs == (v,) and recipe.effect in ("pure", "load")):
                self.recipes[v] = recipe
            if spill or v in self.recipes:
                self.candidates.add(v)

    def _add_spill(self, v):
        if not self.spills:
            _check_stack_ownership(self.kernel)
        # Stack grows down from the launch ABI stack top. Reuse a slot
        # only if the original values never interfered, including dead defs.
        taken = 0
        for other, offset in self.spills.items():
            if other in self.graph.edges[v]:
                width = self.kernel.regs[other].width
                taken |= ((1 << width) - 1) << (-offset // 4 - width)
        width = self.kernel.regs[v].width
        start = 0
        while taken & (((1 << width) - 1) << start):
            start += width
        depth = 4 * (start + width)
        if depth > 1 << 23:
            raise AllocationError("local spill displacement exceeds the signed 24-bit field")
        self.spills[v] = -depth
        self.frame_size = max(self.frame_size, (depth + 7) & -8)

    def reduce(self, graph, values, available):
        """Prefer cheap immutable recipes, then long, rarely used ranges."""
        def cost(v):
            reg = graph.regs[v]
            benefit = reg.width * (len(graph.edges[v]) + 1)
            return (v not in self.recipes, self.uses[v] / benefit, v)

        choices = sorted(self.candidates.intersection(values), key=cost)
        if not choices:
            return None
        # For a known peak, remove at most the excess words before another
        # liveness check. A coloring failure due to holes tries one range.
        excess = max(1, graph.pressure["R"] - available)
        for v in choices:
            self.candidates.remove(v)
            if v in self.recipes:
                self.rematerialized[v] = self.recipes[v]
            else:
                self._add_spill(v)
            excess -= graph.regs[v].width
            if excess <= 0:
                break
        return self._rewrite()

    def _rewrite(self):
        split = self.spills.keys() | self.rematerialized.keys()
        names = set(self.kernel.regs)
        ids = {i.id for i in self.kernel.instructions}
        regs = {v: reg for v, reg in self.kernel.regs.items() if v not in split}
        first = set(self.rematerialized)
        blocks = []
        for block in self.kernel.blocks:
            result = []
            if self.spills and not blocks:
                # A uniform stack pointer keeps the original GPR budget
                # available, even for a tiny register window.
                sp = _fresh(names, "spill.sp")
                regs[sp] = Reg("UR")
                result.append(Inst(_fresh(ids, "spill.sp"), "LDCU $0,c[0x0][0x37c]",
                                   (sp,), origin="spill stack top"))
            for inst in block.instructions:
                if any(v in self.rematerialized for v in inst.defs):
                    continue
                local, stores = {}, []
                for v in dict.fromkeys(inst.uses + inst.defs):
                    if v not in split:
                        continue
                    reg = self.kernel.regs[v]
                    temp = _fresh(names, f"{v}.at.{inst.id}")
                    regs[temp] = reg
                    local[v] = temp
                    if v in self.rematerialized:
                        recipe = self.rematerialized[v]
                        site = recipe.id if v in first else _fresh(ids, f"{recipe.id}.at.{inst.id}")
                        first.discard(v)
                        result.append(replace(recipe, id=site, defs=(temp,), remat=False))
                        continue
                    suffix = {1: "", 2: ".64", 4: ".128"}[reg.width]
                    offset = self.spills[v]
                    if v in inst.uses:
                        result.append(Inst(_fresh(ids, f"{inst.id}.reload.{v}"),
                                           f"LDL{suffix} $0,[$1{offset:#x}]", (temp,), (sp,),
                                           "load", origin=f"reload {v}"))
                    if v in inst.defs:
                        stores.append(Inst(_fresh(ids, f"{inst.id}.spill.{v}"),
                                           f"STL{suffix} [$0{offset:#x}],$1", (), (sp, temp),
                                           "store", origin=f"spill {v}"))
                if local:
                    inst = replace(inst, defs=tuple(local.get(v, v) for v in inst.defs),
                                   uses=tuple(local.get(v, v) for v in inst.uses))
                result.append(inst)
                result.extend(stores)
            blocks.append(replace(block, instructions=tuple(result)))
        return replace(self.kernel, regs=regs, blocks=tuple(blocks))
