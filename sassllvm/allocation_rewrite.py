"""Split predicate and GPR live ranges by rematerialization or spilling."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace

from .allocation_analysis import AllocationError, Interference, RegisterPressureError, live_out
from .model import Inst, Kernel, Reg


def _fresh(names: set[str], preferred: str) -> str:
    name, suffix = preferred, 0
    while name in names:
        suffix += 1
        name = f"{preferred}.{suffix}"
    names.add(name)
    return name


def _check_stack_ownership(kernel):
    # Compiler-generated accesses stay in the fixed area above the spill
    # slots. Hand-written local and generic accesses can alias either.
    local = {"LDL": "LOCAL_LOAD", "STL": "LOCAL_STORE"}
    for inst in kernel.instructions:
        for part in inst.text.split(";"):
            words = part.split()
            if words and words[0].startswith("@"):
                words = words[1:]
            if not words:
                continue
            op = words[0].split(".")[0].upper()
            if (kernel.private_bytes and inst.effect != "inline" and op in local
                    and inst.origin.startswith(local[op])):
                continue
            if op in {"LDL", "STL", "LD", "ST", "GETLMEMBASE", "SETLMEMBASE", "CALL", "RET"}:
                name = "local frame" if kernel.private_bytes else "local spill frame"
                raise AllocationError(f"{inst.id}: cannot share the {name} with {op}")


def _shared_words(values, aliases, regs):
    """Avoid counting physically identical inputs twice in a lower bound."""
    shared, seen = 0, {}
    for v in values:
        if v not in aliases:
            continue
        parent, offset = aliases[v]
        if parent in values:
            shared += regs[v].width
        else:
            # Multiple live copies can outlast their common representative.
            mask = ((1 << regs[v].width) - 1) << offset
            previous = seen.get(parent, 0)
            shared += (mask & previous).bit_count()
            seen[parent] = mask | previous
    return shared


def _frame_bytes(slots):
    depth = -min(slots.values(), default=0)
    return (depth + 7) & -8


def reuse_retry_inputs(kernel, allocation, error):
    """Find split sources of a rejected reuse site with another local read."""
    if error.code not in {"intervening-write", "consumer-mismatch", "source-overwritten",
                          "stall-range", "end-group"}:
        return set()
    split = set(allocation.rematerialized) | allocation.spills.keys()
    if not split:
        return set()
    for block in kernel.blocks:
        # Only the same value used again before a redefinition could hit.
        live = set()
        for inst in reversed(block.instructions):
            live.difference_update(inst.defs)
            if inst.id == error.producer:
                return live.intersection(inst.uses)
            live.update(split.intersection(inst.uses))
    return set()


class SplitPlan:
    """Rebuild from the original stream after each explicit pressure failure.

    Every rewrite retires at least one original live range. Reloads and
    short-lived replacements are never themselves spill candidates.
    """

    def __init__(self, kernel: Kernel, graph: Interference, file: str, available: int, *,
                 rematerialize: bool, spill: bool, aliases, locked, keep=frozenset()):
        self.kernel, self.graph, self.file = kernel, graph, file
        self.shared_base = None
        self.spills: dict[str, int] = {}  # signed byte displacement from c[0][0x37c]
        self.predicate_spills: dict[str, str] = {}  # predicate -> 0/1 GPR carrier
        self.rematerialized: dict[str, Inst] = {}
        definitions = defaultdict(list)
        self.uses = Counter()
        self.protect = set()
        excluded = set(graph.pins) | graph.entry_live | keep
        for inst in kernel.instructions:
            # Spilling cannot shrink an atomic operand set. Even if every
            # value were in memory, it would have to be reloaded here.
            outputs = set(inst.defs)
            # PACK can still write its output in place after splitting
            # inputs, when a short-lived reload can occupy its target lane.
            if inst.early and not inst.word_copies:
                outputs.update(set(inst.uses) - {inst.uses[u] for _, u in inst.ties})
            for operands in (set(inst.uses), outputs):
                values = {v for v in operands if kernel.regs[v].file == file}
                needed = sum(kernel.regs[v].width for v in values)
                if aliases and needed > available:
                    needed -= _shared_words(values, aliases, kernel.regs)
                    # Splitting an equal copy that is essential at this
                    # instruction can make its simultaneous inputs infeasible.
                    for v in values & aliases.keys():
                        parent = aliases[v][0]
                        if kernel.regs[v] == kernel.regs[parent]:
                            self.protect.update((v, parent))
                if needed > available:
                    raise RegisterPressureError(
                        file, tuple(sorted(values)), f"{inst.id}: one instruction requires "
                        f"{needed} simultaneous {file} words, only {available} available")
            for d, u in inst.ties:
                excluded.update((inst.defs[d], inst.uses[u]))
            for v in inst.defs:
                definitions[v].append(inst)
            self.uses.update(set(inst.uses))
        if locked:
            # Keep other halves of a mandatory pair's parent together where
            # possible. The whole quadruple is already reserved there.
            nested = {parent for v, (parent, _) in aliases.items()
                      if kernel.regs[v].width == 2 and kernel.regs[parent].width == 4}
            anchored = nested & {parent for parent, _ in locked.values()}
            self.protect.update(v for v, (parent, _) in aliases.items() if parent in anchored)
            # Two hard pins can name one bit pattern only while its copy
            # chain survives. In particular, reloading a common PHI source
            # twice would give its two snapshots distinct virtual inputs.
            required = locked.keys() | {parent for parent, _ in locked.values()}
            pending = list(required)
            while pending:
                v = pending.pop()
                for inst in definitions[v]:
                    if inst.copy:
                        sources = inst.uses
                    elif inst.word_copies and v in aliases:
                        # A pair can share a pinned quadruple only while its
                        # two scalar extracts still prove the relationship.
                        sources = [u for u in inst.uses if u in aliases
                                   and aliases[u][0] == aliases[v][0]]
                    else:
                        continue
                    for src in sources:
                        if src not in required:
                            required.add(src)
                            pending.append(src)
            self.protect.update(required)
            excluded.update(required)
        self.recipes, self.candidates = {}, set()
        for v in (definitions.keys() & self.uses.keys()) - excluded:
            defs = definitions[v]
            if kernel.regs[v].file != file or any(i.effect == "branch" for i in defs):
                continue
            recipe = defs[0]
            if (file == "R" and rematerialize and len(defs) == 1 and recipe.remat and not recipe.uses
                    and recipe.defs == (v,) and recipe.effect in ("pure", "load")):
                self.recipes[v] = recipe
            # P ranges always use GPR carriers. Only the later R pass
            # may introduce local memory, and only if spill is enabled.
            if file == "P" or spill or v in self.recipes:
                self.candidates.add(v)

    @property
    def frame_size(self):
        return max(self.kernel.private_bytes, _frame_bytes(self.spills))

    def _slot_offset(self, v, slots, neighbors):
        # Stack grows down from the launch ABI stack top. Keep the bitset
        # relative to the fixed area, but align each slot to the ABI top.
        fixed = self.kernel.private_bytes // 4
        taken = 0
        for other in neighbors:
            if other in slots:
                offset = slots[other]
                width = self.kernel.regs[other].width
                taken |= ((1 << width) - 1) << (-offset // 4 - width - fixed)
        width = self.kernel.regs[v].width
        start = -fixed % width
        while taken & (((1 << width) - 1) << start):
            start += width
        depth = 4 * (fixed + start + width)
        if depth > 1 << 23:
            raise AllocationError("local spill displacement exceeds the signed 24-bit field")
        return -depth

    def reduce(self, graph, values, available, aliases, *, preserve_groups=False):
        """Prefer cheap immutable recipes, then long, rarely used ranges."""
        protect = self.protect.copy()
        lanes = {}
        for v, (parent, _) in aliases.items():
            if graph.regs[v] != graph.regs[parent]:
                lanes[v] = parent
            elif preserve_groups:
                protect.update((v, parent))

        def cost(v):
            reg = graph.regs[v]
            benefit = reg.width * (len(graph.edges[v]) + 1)
            return (v in protect, v not in self.recipes, self.uses[v] / benefit, v)

        # Split independent pressure peaks in one rewrite. A range covering
        # several regions only counts once. If the failure was caused by
        # alignment or fragmentation alone, try a single live range.
        peaks = graph.overfull[self.file] or [(available + 1, frozenset(values))]
        essential = {v: aliases[v] for v in protect & aliases.keys() if v not in lanes}
        selected = {}
        for count, live in sorted(peaks, key=lambda pair: -pair[0]):
            if graph.offsets:
                # Locked storage contributes its full group to this peak
                # even where only one scalar or subpair is still live.
                live = frozenset(graph.root[v] for v in live)
            # A reload can still occupy its PACK lane. An ordinary copy
            # may lose its equality after splitting, so count both ends.
            if preserve_groups:
                shared = _shared_words(live, aliases, graph.regs)
            else:
                shared = sum(graph.regs[v].width for v in live if v in lanes and lanes[v] in live)
                if essential:
                    shared += _shared_words(live, essential, graph.regs)
            excess = max(1, count - shared - available)
            excess -= sum(graph.regs[v].width for v in live if v in selected)
            if excess <= 0:
                continue
            choices = self.candidates.intersection(live) - selected.keys()
            for v in sorted(choices, key=cost):
                selected[v] = None
                excess -= graph.regs[v].width
                if excess <= 0:
                    break
        if not selected:
            return None
        # Cheap recipes can make other splits unnecessary, especially
        # when their shorter ranges permit vector coalescing.
        cheap = [v for v in selected if v in self.recipes]
        names = set(self.kernel.regs) | set(self.predicate_spills.values())
        for v in cheap or selected:
            self.candidates.remove(v)
            if self.file == "P":
                self.predicate_spills[v] = _fresh(names, f"{v}.as_gpr")
            elif v in self.recipes:
                self.rematerialized[v] = self.recipes[v]
            else:
                if not self.spills and not self.kernel.private_bytes:
                    _check_stack_ownership(self.kernel)
                self.spills[v] = self._slot_offset(v, self.spills, self.graph.edges[v])
        return self._rewrite()

    def _local_op(self, v, store):
        suffix = {1: "", 2: ".64", 4: ".128"}[self.kernel.regs[v].width]
        offset = self.spills[v]
        if store:
            return f"STL{suffix} [$0{offset:#x}],$1"
        return f"LDL{suffix} $0,[$1{offset:#x}]"

    def share_private_base(self):
        """Retry UR pressure once with the original ABI load dominating later spills."""
        if self.shared_base is not None or not self.spills or not self.kernel.private_bytes:
            return None
        for inst in self.kernel.blocks[0].instructions:
            if inst.effect == "branch":
                break
            if (inst.origin == "private stack top" and inst.effect == "pure"
                    and inst.defs == ("frame.sp",) and not inst.uses
                    and self.kernel.regs["frame.sp"] == Reg("UR")
                    and "".join(inst.text.split()) == "LDCU$0,c[0x0][0x37c]"
                    and sum("frame.sp" in i.defs for i in self.kernel.instructions) == 1):
                self.shared_base = inst
                return self._rewrite()
        return None

    def _rewrite(self):
        self.temps, self.reloads, self.access = {}, set(), {}
        split = self.spills.keys() | self.rematerialized.keys() | self.predicate_spills.keys()
        names = set(self.kernel.regs) | set(self.predicate_spills.values())
        ids = {i.id for i in self.kernel.instructions}
        regs = {v: reg for v, reg in self.kernel.regs.items() if v not in split}
        regs.update({v: Reg() for v in self.predicate_spills.values()})
        first = set(self.rematerialized)
        blocks = []
        for block in self.kernel.blocks:
            result = []
            if self.spills and not blocks:
                # A uniform stack pointer keeps the original GPR budget
                # available, even for a tiny register window.
                self.pointer = sp = _fresh(names, "spill.sp")
                self.prologue = _fresh(ids, "spill.sp")
                regs[sp] = Reg("UR")
                result.append(Inst(self.prologue, "LDCU $0,c[0x0][0x37c]",
                                   (sp,), origin="spill stack top"))
            for inst in block.instructions:
                if inst is self.shared_base:
                    sp = inst.defs[0]
                if any(v in self.rematerialized for v in inst.defs):
                    continue
                local, stores = {}, []
                for v in dict.fromkeys(inst.uses + inst.defs):
                    if v not in split:
                        continue
                    reg = self.kernel.regs[v]
                    temp = _fresh(names, f"{v}.at.{inst.id}")
                    regs[temp] = reg
                    self.temps[temp] = v
                    local[v] = temp
                    if v in self.rematerialized:
                        recipe = self.rematerialized[v]
                        site = recipe.id if v in first else _fresh(ids, f"{recipe.id}.at.{inst.id}")
                        if site != recipe.id:
                            self.reloads.add(site)
                        first.discard(v)
                        result.append(replace(recipe, id=site, defs=(temp,), remat=False))
                        continue
                    if v in self.predicate_spills:
                        carrier = self.predicate_spills[v]
                        if v in inst.uses:
                            result.append(Inst(_fresh(ids, f"{inst.id}.restore.{v}"),
                                               "ISETP.NE.AND $0,PT,$1,RZ,PT",
                                               (temp,), (carrier,), origin=f"restore {v}"))
                        if v in inst.defs:
                            stores.append(Inst(_fresh(ids, f"{inst.id}.save.{v}"),
                                               "SEL $0,RZ,1,!$1", (carrier,), (temp,),
                                               origin=f"save {v}"))
                        continue
                    if v in inst.uses:
                        site = _fresh(ids, f"{inst.id}.reload.{v}")
                        self.reloads.add(site)
                        self.access[site] = (v, False)
                        result.append(Inst(site, self._local_op(v, False), (temp,), (sp,),
                                           "load", origin=f"reload {v}"))
                    if v in inst.defs:
                        site = _fresh(ids, f"{inst.id}.spill.{v}")
                        self.access[site] = (v, True)
                        stores.append(Inst(site, self._local_op(v, True), (), (sp, temp),
                                           "store", origin=f"spill {v}"))
                if local:
                    inst = replace(inst, defs=tuple(local.get(v, v) for v in inst.defs),
                                   uses=tuple(local.get(v, v) for v in inst.uses))
                result.append(inst)
                result.extend(stores)
            blocks.append(replace(block, instructions=tuple(result)))
        if self.shared_base and not any(self.pointer in i.uses for i in blocks[0].instructions):
            # All accesses follow the existing load, including in successor blocks.
            del regs[self.pointer]
            blocks[0] = replace(blocks[0], instructions=blocks[0].instructions[1:])
        return replace(self.kernel, regs=regs, blocks=tuple(blocks))

    def forward_reloads(self, kernel, graph, bindings, aliases):
        """Reuse an undisturbed copy within a block.

        Redirect the short-lived temporary to its surviving predecessor,
        then let the allocator recompute interference for the longer range.
        """
        if not self.reloads:
            return kernel
        groups = {v: parent for v, (parent, _) in aliases.items()}
        groups.update({v: v for v in groups.values()})

        def survives(prev, dst, owner):
            if prev is None or prev in groups or dst in groups:
                return False
            base = bindings[prev]
            end = base + kernel.regs[prev].width
            if any(owner.get(n) != prev for n in range(base, end)):
                return False
            # A different color must remain available through the consumer,
            # including any intervening reloads and early-clobber outputs.
            return base == bindings[dst] or all(
                bindings[v] >= end or bindings[v] + graph.regs[v].width <= base
                for v in graph.edges[dst])

        removed, blocks = set(), []
        for block in kernel.blocks:
            result, latest, owner, redirect = [], {}, {}, {}
            for inst in block.instructions:
                if inst.id in self.reloads:
                    dst = inst.defs[0]
                    prev = latest.get(self.temps[dst])
                    if survives(prev, dst, owner):
                        removed.add(dst)
                        redirect[dst] = prev
                        continue
                if redirect and any(v in redirect for v in inst.uses + inst.defs):
                    inst = replace(inst, defs=tuple(redirect.get(v, v) for v in inst.defs),
                                   uses=tuple(redirect.get(v, v) for v in inst.uses))
                result.append(inst)
                if inst.effect in ("branch", "inline", "fence"):
                    latest.clear()
                    owner.clear()
                    continue
                for v in inst.defs:
                    if kernel.regs[v].file != "R":
                        continue
                    if v in self.temps:
                        latest[self.temps[v]] = v
                    # A lane definition reserves all words of its tuple.
                    group = groups.get(v, v)
                    for n in range(bindings[group], bindings[group] + kernel.regs[group].width):
                        owner[n] = v
            blocks.append(replace(block, instructions=tuple(result)))
        if removed:
            regs = {v: reg for v, reg in kernel.regs.items() if v not in removed}
            kernel = replace(kernel, regs=regs, blocks=tuple(blocks))
        return self._prune_stores(kernel) if self.spills else kernel

    def _prune_stores(self, kernel):
        """Run liveness on the private spill slots, including CFG backedges."""
        memory, loaded = [], set()
        for block in kernel.blocks:
            ops = []
            for inst in block.instructions:
                if inst.id not in self.access:
                    continue
                v, store = self.access[inst.id]
                if store:
                    ops.append(Inst(inst.id, "", defs=(v,)))
                else:
                    ops.append(Inst(inst.id, "", uses=(v,)))
                    loaded.add(v)
            memory.append(replace(block, instructions=tuple(ops)))
        outgoing = live_out(replace(self.kernel, blocks=tuple(memory)))
        dead = set()
        edges = {v: set() for v in loaded}
        for block in memory:
            live = outgoing[block.id]
            for inst in reversed(block.instructions):
                if inst.uses:
                    live.update(inst.uses)
                    continue
                v = inst.defs[0]
                if v not in live:
                    dead.add(inst.id)
                    continue
                # Every retained store must preserve all other live slots.
                # A forwarded read extends a GPR lifetime but needs no slot.
                live.remove(v)
                edges[v].update(live)
                for other in live:
                    edges[other].add(v)

        def pack(order, conflicts):
            slots = {}
            for v in order:
                slots[v] = self._slot_offset(v, slots, conflicts[v])
            return slots

        keep = [v for v in self.spills if v in loaded]
        baseline = self.spills if len(keep) == len(self.spills) else pack(keep, self.graph.edges)
        # Place wide slots before scalars can fragment their aligned windows.
        # Preserve the old layout unless this actually shrinks the ABI frame.
        order = sorted(keep, key=lambda v: (-self.kernel.regs[v].width, -len(edges[v])))
        slots = min(baseline, pack(order, edges), key=_frame_bytes)
        if not dead and slots is self.spills:
            return kernel

        self.spills = slots
        if not keep:
            dead.add(self.prologue)
            kernel = replace(kernel, regs={v: r for v, r in kernel.regs.items() if v != self.pointer})
        blocks = []
        for block in kernel.blocks:
            ops = []
            for inst in block.instructions:
                if inst.id in dead:
                    continue
                if inst.id in self.access:
                    inst = replace(inst, text=self._local_op(*self.access[inst.id]))
                ops.append(inst)
            blocks.append(replace(block, instructions=tuple(ops)))
        return replace(kernel, blocks=tuple(blocks))
