"""Local instruction ordering before physical assignment.

The editor and the list scheduler use exactly the same dependence relation.
This pass changes neither the instruction templates nor control codes.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from heapq import heappop, heappush

from .model import Block, Inst, Kernel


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


def dependencies(block: Block, locked=frozenset()) -> tuple[Edge, ...]:
    """Return mandatory precedences for any permutation of this block.

    Vregs after PHI elimination can have several definitions. A predicated
    update explicitly reads the previous value. Keep readers on both sides
    of the correct definition, including a read of the block input.
    """
    edges = []
    writers = {}
    readers = defaultdict(list)
    store, loads = None, []
    barrier, region = None, []
    for inst in block.instructions:
        site = inst.id
        for v in dict.fromkeys(inst.uses):
            if v in writers:
                edges.append(Edge(writers[v], site, "RAW", v))
        for v in inst.defs:
            if v in writers:
                edges.append(Edge(writers[v], site, "WAW", v))
            edges.extend(Edge(r, site, "WAR", v) for r in readers.pop(v, ()))
            writers[v] = site
        for v in dict.fromkeys(inst.uses):
            readers[v].append(site)

        # Only ordinary loads commute. No alias promises are needed.
        if inst.effect in ("load", "store"):
            if store is not None:
                edges.append(Edge(store, site, "memory"))
            if inst.effect == "load":
                loads.append(site)
            else:
                edges.extend(Edge(r, site, "memory") for r in loads)
                store, loads = site, []

        # A fence is also an anchor for every instruction in the next
        # region. Preserve destructive ties even when the two names differ.
        if barrier is not None:
            edges.append(Edge(barrier[0], site, barrier[1]))
        if site in locked or inst.ties or inst.effect not in ("pure", "load", "store"):
            reason = "locked" if site in locked else "tie" if inst.ties else inst.effect
            edges.extend(Edge(r, site, reason) for r in region)
            barrier, region = (site, reason), []
        else:
            region.append(site)
    return tuple(edges)


def validate_order(before: Kernel, after: Kernel, locked=frozenset()) -> None:
    """Check a complete order, allowing coordinated moves in one transaction."""
    for old, new in zip(before.blocks, after.blocks, strict=True):
        position = {inst.id: n for n, inst in enumerate(new.instructions)}
        if (old.id != new.id or len(position) != len(new.instructions)
                or position.keys() != {i.id for i in old.instructions}):
            raise ValueError(f"{old.id}: order must be a permutation within the block")
        for edge in dependencies(old, locked):
            if position[edge.before] >= position[edge.after]:
                raise OrderError(edge)


def _priority_delay(inst: Inst) -> int:
    # Heuristic ranking units only. The real operand-specific interlocks
    # are solved from the assigned physical words by the sm120 scheduler.
    opcode = inst.text.split(None, 1)[0].split(".")[0]
    if inst.effect == "load" or opcode in {"LDC", "LDCU", "S2R"}:
        return 12
    return 4


def _schedule(block: Block, locked) -> Block:
    """Prefer ready operations on long chains, preserving source order on ties."""
    insts = block.instructions
    index = {i.id: n for n, i in enumerate(insts)}
    if len(index) != len(insts):
        raise ValueError(f"{block.id}: duplicate instruction id")
    users = [dict() for _ in insts]
    remaining = [0] * len(insts)
    for edge in dependencies(block, locked):
        a, b = index[edge.before], index[edge.after]
        delay = _priority_delay(insts[a]) if edge.kind == "RAW" else 1
        if b not in users[a]:
            remaining[b] += 1
        users[a][b] = max(users[a].get(b, 0), delay)

    height = [1] * len(insts)
    for a in reversed(range(len(insts))):
        if users[a]:
            height[a] = max(delay + height[b] for b, delay in users[a].items())

    # A ready heap and a pending heap avoid rescanning the entire block
    # for each independent instruction in an unrolled kernel.
    pending = [(0, a) for a, n in enumerate(remaining) if not n]
    ready = []
    earliest = [0] * len(insts)
    tick, result = 0, []
    while pending or ready:
        if not ready:
            tick = max(tick, pending[0][0])
        while pending and pending[0][0] <= tick:
            _, a = heappop(pending)
            heappush(ready, (-height[a], a))
        _, a = heappop(ready)
        result.append(insts[a])
        for b, delay in users[a].items():
            earliest[b] = max(earliest[b], tick + delay)
            remaining[b] -= 1
            if not remaining[b]:
                heappush(pending, (earliest[b], b))
        tick += 1 + insts[a].text.count(";")
    return replace(block, instructions=tuple(result))


def order(kernel: Kernel, *, locked=frozenset()) -> Kernel:
    """List-schedule each basic block without crossing a lock or side effect."""
    return replace(kernel, blocks=tuple(_schedule(b, locked) for b in kernel.blocks))
