"""Local instruction ordering before physical assignment.

The editor and the list scheduler use exactly the same dependence relation.
This pass changes neither the instruction templates nor control codes.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from heapq import heappop, heappush

from .allocation_analysis import LIMITS, AllocationError, live_out, tie_roots
from .constraints import merge_constraints
from .model import Block, Inst, Kernel
from .ordering_heuristics import Ready, reduce_pressure
from .ordering_staging import INTERLEAVE, enabled_group, staging_group
from .warp import data_collective


STRATEGIES = ("default", "pressure", "reuse", "source")
_SPACES = ("global", "shared", "local", "constant")


def memory_space(inst: Inst) -> str | None:
    """Recognize ordinary one-space loads and stores from LLVM lowering.

    Residual generic pointers are global. Only proven frame objects and
    immutable bank 3 tables get the local and constant domains. Unknown
    forms participate in every domain.
    """
    if inst.effect not in ("load", "store") or ";" in inst.text or "\n" in inst.text or inst.alternatives:
        return None
    name = inst.origin.partition(" ")[0]
    load = inst.effect == "load"
    if name.startswith("LOCAL_"):
        prefix = "LOCAL_LOAD" if load else "LOCAL_STORE"
        stem, _, mode = name.rpartition("_")
        if mode not in ("IMM", "REG") or not stem.startswith(prefix):
            return None
        space, base = "local", "LDL" if load else "STL"
        suffix = stem[len(prefix):]
    elif name.startswith("LDC3_"):
        stem, _, mode = name.rpartition("_")
        if (not load or mode not in ("IMM", "A32", "A64") or "c[0x3][" not in inst.text
                or stem not in ("LDC3", "LDC3_SIGNED", "LDC3_64")):
            return None
        space, base = "constant", "LDC"
        suffix = "64" if stem == "LDC3_64" else stem[4:]
    else:
        op = name[:3]
        if op not in (("LDG", "LDS") if load else ("STG", "STS")):
            return None
        shared = op.endswith("S")
        space = "shared" if shared else "global"
        suffix = name[3:].removesuffix("_A64") if shared else name[3:]
        base = op if shared else op + ".E"
    if suffix == "":
        formats = ("", ".U8", ".U16")
    elif suffix == "_SIGNED" and load:
        formats = (".S8", ".S16")
    elif suffix in ("64", "128"):
        formats = ("." + suffix,)
    else:
        return None
    mnemonic = inst.text.partition(" ")[0]
    if not mnemonic.startswith(base) or mnemonic[len(base):] not in formats:
        return None
    return space


@dataclass(frozen=True)
class Edge:
    before: str
    after: str
    kind: str
    value: str | None = None


class OrderError(ValueError):
    def __init__(self, edge: Edge):
        self.edge = edge
        detail = f" on {edge.value}" if edge.value is not None else ""
        super().__init__(f"{edge.before} must precede {edge.after} ({edge.kind}{detail})")


def shared_words(kernel: Kernel, pins=None, *, clobbers=None) -> dict[str, tuple[str, ...]]:
    """Fixed physical words used by more than one group of tied operands.

    A fixed inline output can still be waiting for its copy to an ordinary
    virtual register when the next inline input is moved to the same word.
    Tied inputs inherit the pin of their output, including each tuple word.
    """
    if not (kernel.pins or pins):
        return {}
    combined, _ = merge_constraints(kernel, pins)
    roots = tie_roots(kernel)
    owners = defaultdict(set)
    for group in (clobbers or {}).values():
        for word in group:
            owners[word].add(None)
    words = {}
    for v, base in combined.items():
        if v not in roots or type(base) is not int:
            raise AllocationError(f"invalid register pin {v}={base!r}")
        reg = kernel.regs[v]
        group = tuple(f"{reg.file}{base + offset}" for offset in range(reg.width))
        if words.setdefault(roots[v], group) != group:
            raise AllocationError(f"{v}: inconsistent pins for tied register {roots[v]}")
        for word in group:
            owners[word].add(roots[v])
    aliases = {root: tuple(w for w in group if len(owners[w]) > 1)
               for root, group in words.items()}
    return {v: aliases[r] for v, r in roots.items() if aliases.get(r)}


def _register_edges(block, fixed=None, clobbers=None):
    def operands(names):
        if fixed is not None:
            names = (w for v in names for w in fixed.get(v, ()))
        return dict.fromkeys(names)

    writers = {}
    readers = defaultdict(list)
    for inst in block.instructions:
        site = inst.id
        uses = operands(inst.uses)
        for v in uses:
            if v in writers:
                yield Edge(writers[v], site, "RAW", v)
        defs = operands(inst.defs)
        if clobbers and site in clobbers:
            defs.update(dict.fromkeys(clobbers[site]))
        for v in defs:
            if v in writers:
                yield Edge(writers[v], site, "WAW", v)
            for r in readers.pop(v, ()):
                yield Edge(r, site, "WAR", v)
            writers[v] = site
        for v in uses:
            readers[v].append(site)


def fixed_dependencies(block, fixed, *, clobbers=None) -> tuple[Edge, ...]:
    """Conservative bounds for moving one fixed live range at a time."""
    return tuple(_register_edges(block, fixed, clobbers)) if fixed else ()


def dependencies(block: Block, locked=frozenset(), *, interleave="none") -> tuple[Edge, ...]:
    """Return mandatory precedences for any permutation of this block.

    Vregs after PHI elimination can have several definitions. A predicated
    update explicitly reads the previous value. Keep readers on both sides
    of the correct definition, including a read of the block input.
    """
    if interleave not in INTERLEAVE:
        raise ValueError(f"unknown interleave policy {interleave!r}")
    edges = list(_register_edges(block))
    ordered = dict.fromkeys(_SPACES)
    loads = {space: [] for space in _SPACES}
    barrier, region = None, []
    for inst in block.instructions:
        site = inst.id
        # A data collective orders memory and other collectives, leaving
        # independent arithmetic free to occupy otherwise empty slots.
        stage = enabled_group(inst, interleave)
        collective = data_collective(inst) or stage == "matrix"
        if inst.effect in ("load", "store") or collective or stage:
            # A store closes only the load group in its own domain. A
            # collective or unknown provenance joins all memory chains.
            space = memory_space(inst)
            predecessors = {}
            for domain in _SPACES if space is None else (space,):
                if ordered[domain] is not None:
                    prev, was_collective = ordered[domain]
                    predecessors[prev] = "collective" if collective or was_collective else "memory"
                if inst.effect == "load":
                    loads[domain].append(site)
                else:
                    predecessors.update(dict.fromkeys(loads[domain], "collective" if collective else "memory"))
                    ordered[domain], loads[domain] = (site, collective), []
            edges.extend(Edge(prev, site, kind) for prev, kind in predecessors.items())

        # A fence is also an anchor for every instruction in the next
        # region. Preserve destructive ties even when the two names differ.
        if barrier is not None:
            edges.append(Edge(barrier[0], site, barrier[1]))
        fence = inst.effect not in ("pure", "load", "store") and not (collective or stage)
        if site in locked or inst.ties or fence:
            reason = "locked" if site in locked else "tie" if inst.ties else inst.effect
            edges.extend(Edge(r, site, reason) for r in region)
            barrier, region = (site, reason), []
        else:
            region.append(site)
    return tuple(edges)


def validate_staging_move(insts, old, new, interleave):
    """Require explicit permission on every move that crosses a staging site.

    Data and memory edges are still checked against the completed batch.
    A scoped permission must never relax a different move in the batch.
    """
    if old == new or interleave == "all":
        return
    moving = insts[old]
    group = staging_group(moving)
    for i in range(min(old, new), max(old, new) + 1):
        if i == old:
            continue
        other = insts[i]
        for boundary in (group, staging_group(other)):
            if boundary and boundary != interleave:
                a, b = (moving, other) if old < new else (other, moving)
                raise OrderError(Edge(a.id, b.id, "fence", boundary))


def validate_order(before: Kernel, after: Kernel, locked=frozenset(), *, interleave="none") -> None:
    """Check a complete order, allowing coordinated moves in one transaction."""
    for old, new in zip(before.blocks, after.blocks, strict=True):
        position = {inst.id: n for n, inst in enumerate(new.instructions)}
        if (old.id != new.id or len(position) != len(new.instructions)
                or position.keys() != {i.id for i in old.instructions}):
            raise ValueError(f"{old.id}: order must be a permutation within the block")
        for edge in dependencies(old, locked, interleave=interleave):
            if position[edge.before] >= position[edge.after]:
                raise OrderError(edge)


def _priority_delay(inst: Inst, interleave="none") -> int:
    # Heuristic ranking units only. The real operand-specific interlocks
    # are solved from the assigned physical words by the sm120 scheduler.
    parts = inst.text.split(None, 1)
    opcode = parts[0].partition(".")[0] if parts else ""
    if inst.effect == "load" or opcode in {"LDC", "LDCU", "S2R"}:
        return 12
    if opcode == "SHFL" and data_collective(inst):
        # A shuffle result is scoreboarded. Keep the consumer pending
        # long enough to schedule a short independent chain first.
        return 8
    if opcode in ("HMMA", "IMMA", "QMMA") and enabled_group(inst, interleave):
        # Favor independent work over a pending MMA accumulator consumer.
        # The physical scheduler checks the actual connector-specific gap.
        return 29
    return 4


def _schedule(block: Block, locked, fixed, regs, *, reuse=False, live=None,
              file=None, reverse_ties=False, clobbers=None, interleave="none") -> Block:
    """Prefer ready operations on long chains, preserving source order on ties."""
    insts = block.instructions
    index = {i.id: n for n, i in enumerate(insts)}
    if len(index) != len(insts):
        raise ValueError(f"{block.id}: duplicate instruction id")
    users = [dict() for _ in insts]
    remaining = [0] * len(insts)
    edges = dependencies(block, locked, interleave=interleave)
    for edge in edges + fixed_dependencies(block, fixed, clobbers=clobbers):
        a, b = index[edge.before], index[edge.after]
        delay = _priority_delay(insts[a], interleave) if edge.kind == "RAW" else 1
        if b not in users[a]:
            remaining[b] += 1
        users[a][b] = max(users[a].get(b, 0), delay)

    if live is not None:
        chosen = reduce_pressure(insts, users, regs, live, file=file, reverse_ties=reverse_ties)
        return replace(block, instructions=chosen)

    height = [1] * len(insts)
    for a in reversed(range(len(insts))):
        if users[a]:
            height[a] = max(delay + height[b] for b, delay in users[a].items())

    # A ready heap and a pending heap avoid rescanning the entire block
    # for each independent instruction in an unrolled kernel.
    pending = [(0, a) for a, n in enumerate(remaining) if not n]
    ready = Ready(insts, regs, reuse)
    earliest = [0] * len(insts)
    tick, result = 0, []
    while pending or ready:
        if not ready:
            tick = max(tick, pending[0][0])
        while pending and pending[0][0] <= tick:
            _, a = heappop(pending)
            ready.push(height[a], a)
        a = ready.pop()
        result.append(insts[a])
        for b, delay in users[a].items():
            earliest[b] = max(earliest[b], tick + delay)
            remaining[b] -= 1
            if not remaining[b]:
                heappush(pending, (earliest[b], b))
        tick += 1 + insts[a].text.count(";")
    return replace(block, instructions=tuple(result))


def order(kernel: Kernel, *, locked=frozenset(), pins=None, strategy="default",
          pressure_file=None, reverse_ties=False, block: str | None = None,
          clobbers: dict[str, tuple[str, ...]] | None = None, interleave="none") -> Kernel:
    """List-schedule all blocks or one named block within the same CFG.

    The pressure strategy works backwards and can focus on one register
    file. The reuse strategy groups ready operations sharing operand slots.
    The source strategy preserves the supplied order. For a local edit,
    keep all outside instructions in place and include their live ranges.
    Clobbers map sites to pinned words also written by local operand copies.
    interleave can allow ALU work across recognized matrix or async sites
    while preserving the entire sequence of memory effects and collectives.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown ordering strategy {strategy!r}")
    if interleave not in INTERLEAVE:
        raise ValueError(f"unknown interleave policy {interleave!r}")
    if pressure_file is not None and (not isinstance(pressure_file, str) or pressure_file not in LIMITS):
        raise ValueError(f"unknown pressure file {pressure_file!r}")
    if block is not None and (not isinstance(block, str) or all(b.id != block for b in kernel.blocks)):
        raise ValueError(f"unknown basic block {block!r}")
    if strategy == "source":
        return kernel
    if not (pins or kernel.pins) and strategy != "default":
        tie_roots(kernel)  # Check register references and CFG edges before using them.
    fixed = shared_words(kernel, pins, clobbers=clobbers)
    outgoing = live_out(kernel) if strategy == "pressure" else {}
    blocks = tuple(b if block is not None and b.id != block else
                   _schedule(b, locked, fixed, kernel.regs, reuse=strategy == "reuse", clobbers=clobbers,
                             live=outgoing.get(b.id), file=pressure_file, reverse_ties=reverse_ties,
                             interleave=interleave)
                   for b in kernel.blocks)
    return replace(kernel, blocks=blocks)
