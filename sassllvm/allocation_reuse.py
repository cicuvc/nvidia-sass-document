"""Repair an infeasible required reuse mark by constraining GPR parity.

A scalar held in a collector slot can survive other reads of that slot
when every intervening GPR uses the other bank. Generate a candidate from
these necessary conditions. The assembler rechecks the whole assignment.
"""
from __future__ import annotations

from collections import defaultdict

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


def _components(edges, assigned):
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
    return choices


def _orientations(choices, graph, base, banks):
    """Skip combinations which cannot fit the two banks at peak pressure."""
    peak = {graph.root[v] for v in graph.peak_live["R"]}
    # Every variable in a component is an unpinned scalar. Its domain
    # respects the current register window and the caller's reservations.
    free = 0
    costs, total = [], 0
    for options in choices:
        names = peak.intersection(options[0])
        total += len(names)
        costs.append([sum(p[v] == 0 for v in names) for p in options])
        for v in options[0]:
            free |= base[v]
    capacity = [(free & bits).bit_count() for bits in banks]
    for v in peak:
        width = graph.regs[v].width
        if width > 1:
            capacity[0] -= width // 2
            capacity[1] -= width // 2
        elif v in graph.pins:
            capacity[graph.pins[v] & 1] -= 1

    # Bit k of suffix[i] means that k even words from the first i
    # components can still fit after orienting all remaining components.
    lower, upper = max(0, total - capacity[1]), min(total, capacity[0])
    if lower > upper:
        return
    suffix = [0] * (len(costs) + 1)
    suffix[-1] = (1 << (upper + 1)) - (1 << lower)
    for i in reversed(range(len(costs))):
        for count in costs[i]:
            suffix[i] |= suffix[i + 1] >> count

    # A bit per component records which of its two orientations to take.
    # Keep the same search budget and preference for fewer parity changes.
    paths = [(0, 0)]
    for i, row in enumerate(costs):
        paths = [(n + count, bits | (flip << i))
                 for n, bits in paths for flip, count in enumerate(row)
                 if suffix[i + 1] & (1 << (n + count))][:8]
        if not paths:
            return
    for _, bits in paths:
        yield {v: bank for i, options in enumerate(choices)
               for v, bank in options[(bits >> i) & 1].items()}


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
    choices = _components(edges, assigned)
    if not choices:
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
        for parity in _orientations(choices, graph, base, banks):
            if all(assigned[v] & 1 == b for v, b in parity.items()):
                continue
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
