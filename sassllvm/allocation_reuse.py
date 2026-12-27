"""Repair an infeasible required reuse mark by constraining GPR parity.

A scalar held in a collector slot can survive other reads of that slot
when every intervening GPR uses the other bank. Generate a candidate from
these necessary conditions. The assembler rechecks the whole assignment.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import islice, product

from .allocation import _color
from .allocation_analysis import LIMITS, RegisterPressureError
from .reuse import ReuseError, resolve


def _words(inst, slot):
    return [n for (file, n), roles in inst.data_reads.items()
            if file == "GPR" and n != 255 and slot in roles]


def _edges(machine, ids, owners, resolved):
    """Link operands which must use opposite banks. 0 and 1 anchor constants."""
    edges = defaultdict(set, {0: {1}, 1: {0}})

    def token(pc, n):
        v = owners[ids[pc]].get(n, n)
        return v & 1 if isinstance(v, int) else v

    for block in machine.blocks:
        pcs = block.instructions
        for pos, pc in enumerate(pcs):
            for slot in resolved.get(pc, ()):
                op = machine.instructions[pc]
                words = _words(op, slot)
                if len(words) != 1:
                    # Wide sources already use both banks.
                    continue
                word, = words
                if ("GPR", word) in op.writes:
                    return None
                a = token(pc, word)
                for index in range(pos + 1, len(pcs)):
                    other = machine.instructions[pcs[index]]
                    if other.guard is not None:
                        return None
                    if other.description["timing"]["instruction_type"] == "INST_TYPE_COUPLED_MATH":
                        read = _words(other, slot)
                        if read == words:
                            break
                        if len(read) > 1:
                            return None
                        if read:
                            b = token(other.id, read[0])
                            edges[a].add(b)
                            edges[b].add(a)
                    if ("GPR", word) in other.writes:
                        return None
                else:
                    return None
    return edges


def _orientations(edges, assigned):
    """Two-color each component. Prefer the fewest changes to current banks."""
    seen, choices = set(), []
    for root in (0, *sorted(v for v in edges if isinstance(v, str))):
        if root in seen:
            continue
        sides, pending = {root: 0}, [root]
        while pending:
            v = pending.pop()
            for neighbor in edges[v]:
                if neighbor not in sides:
                    sides[neighbor] = 1 - sides[v]
                    pending.append(neighbor)
                elif sides[neighbor] == sides[v]:
                    return  # odd cycle or incompatible fixed bank
        seen.update(sides)
        names = sorted(v for v in sides if isinstance(v, str))
        if names:
            variants = [{v: sides[v] ^ flip for v in names}
                        for flip in ((0,) if root == 0 else (0, 1))]
            variants.sort(key=lambda parity: sum((assigned[v] & 1) != parity[v] for v in names))
            choices.append(variants)
    for parts in islice(product(*choices), 8):
        yield {v: bank for part in parts for v, bank in part.items()}


def _local(graph, assigned, masks, parity):
    """Preserve unrelated colors when free opposite-bank words suffice."""
    moving = {v for v, bank in parity.items() if assigned[v] & 1 != bank}
    colors = assigned.copy()
    for v in sorted(moving, key=lambda x: (-len(graph.edges[x]), x)):
        free = masks[v]
        for n in graph.edges[v] - moving:
            free &= ~(((1 << graph.regs[n].width) - 1) << colors[n])
        if not free:
            return None
        colors[v] = (free & -free).bit_length() - 1
        moving.remove(v)
    return colors


def repair(machine, ids, owners, required, graph, assigned, domains, window):
    try:
        resolved = resolve(required, ids)
    except ReuseError:
        return None
    edges = _edges(machine, ids, owners, resolved)
    if not edges:
        return None
    variants = [p for p in _orientations(edges, assigned)
                if any(assigned[v] & 1 != bank for v, bank in p.items())]
    if not variants:
        return None

    regs = {v: r for v, r in graph.regs.items() if r.file == "R"}
    even = sum(1 << n for n in range(0, LIMITS["R"], 2))
    banks = (even, even << 1)
    # Try the same rounded register count first. Only an explicit request
    # may grow it, and never beyond the original legal domains.
    maximum = max(domains[v].bit_length() + r.width - 1 for v, r in regs.items())
    for end in (window, maximum) if window < maximum else (window,):
        base = {v: domains[v] & ((1 << (end - r.width + 1)) - 1) for v, r in regs.items()}
        attempts = []
        for parity in variants:
            masks = {v: base[v] & banks[b] for v, b in parity.items()}
            if not all(masks.values()):
                continue
            if candidate := _local(graph, assigned, masks, parity):
                return candidate
            attempts.append(masks)
        # A full window may require moving unrelated occupants or an
        # aligned tuple. Bound full recoloring separately for large kernels.
        for masks in attempts[:1 if len(ids) > 512 else 4]:
            try:
                return assigned | _color(graph, base | masks)
            except RegisterPressureError:
                continue
    return None
