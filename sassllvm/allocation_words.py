"""Propose block-local aliases for pure copies and lanes of aligned tuples."""

from __future__ import annotations

from collections import Counter, defaultdict

from .allocation_analysis import AllocationError, tie_roots
from .allocation_phi import incoming_aliases, incoming_groups
from .render import word_moves


def pinned_aliases(aliases, pins):
    """Keep only proven equalities that can resolve a hard pin overlap."""
    fixed = {v: pair for v, pair in aliases.items() if v in pins}
    counts = Counter(fixed.values())
    return {v: pair for v, pair in fixed.items() if pair[0] in pins or counts[pair] > 1}


def _whole_copies(copies, excluded, last, pins, words):
    """Share immutable copies that remain live together.

    A later destructive update invalidates the equality proof. Reject
    such names globally, even if they participate in several copy chains.
    Keep whole groups separate from scalar-to-lane aliases.
    """
    blocked = excluded | words.keys() | {v for v, _ in words.values()}
    leaders, groups = {}, defaultdict(list)
    for pos, dst, src in copies:
        if dst in blocked or src in blocked:
            continue
        leader = leaders.get(src, src)
        leaders[dst] = leader
        if not groups[leader]:
            groups[leader].append((-1, leader))
        groups[leader].append((pos, dst))

    aliases = {}
    for group in groups.values():
        # Distinct hard locations need distinct storage, even for the
        # same value. Only group the unpinned members with one another
        # if pinned members disagree on a common location.
        separate = len({pins[v] for _, v in group if v in pins}) > 1
        by_pin = defaultdict(list)
        for pos, v in group:
            by_pin[pins.get(v) if separate else None].append((pos, v))
        for members in by_pin.values():
            # Non-overlapping ranges already have a preference in the
            # post-coloring coalescer and need no extended lifetime.
            leader = members[0][1]
            end = last.get(leader, -1)
            for pos, v in members[1:]:
                if end > pos:
                    aliases.update((name, (leader, 0)) for _, name in members[1:])
                    break
                end = last.get(v, -1)
    return aliases


def _lanes(kernel, candidates, excluded, pins, limits, forbidden):
    # Give assembly of an output vector priority over extraction from an
    # input vector. A scalar can name just one lane of one physical tuple.
    fixed, aliases, packs = pins.copy(), {}, {}
    for kind, scalar, vector, lane in sorted(candidates, key=lambda c: c[0]):
        if scalar in aliases or scalar in excluded or vector in excluded:
            continue
        if scalar in pins:
            base = pins[scalar] - lane
            width = kernel.regs[vector].width
            if (base < 0 or base % width or base + width > limits["R"]
                    or fixed.get(vector, base) != base
                    or forbidden["R"] & (((1 << width) - 1) << base)):
                continue
            fixed[vector] = base
        aliases[scalar] = (vector, lane)
        if kind == 0:
            packs[scalar] = (vector, lane)
    if aliases:
        yield aliases
    if packs and packs != aliases:
        # Extraction can extend the whole input vector across many scalar
        # operations. Release it while still building the output in place.
        yield packs
    yield {}


def proposals(kernel, pins, limits, forbidden):
    """Yield member -> (parent, offset) proposals, ending with plain coloring.

    A single-definition value and its copy hold identical bits throughout
    their overlap. Other definitions, ties and reads before definition
    rule a value out, including loop PHI transfers across block boundaries.
    """
    if not any(i.copy or i.word_copies for i in kernel.instructions):
        yield {}
        return
    tie_roots(kernel)
    defined, excluded, last = set(), set(), {}
    candidates, copies = [], []
    for block in kernel.blocks:
        local = set()
        for pos, inst in enumerate(block.instructions):
            excluded.update(v for v in inst.uses if v not in local)
            excluded.update(v for v in inst.defs if v in defined)
            for d, u in inst.ties:
                excluded.update((inst.defs[d], inst.uses[u]))
            local.update(inst.defs)
            defined.update(inst.defs)
            for v in inst.uses:
                last[v] = pos
            if inst.copy and not inst.early:
                copies.append((pos, inst.defs[0], inst.uses[0]))
            if not inst.word_copies:
                continue
            try:
                moves = word_moves(inst, kernel.regs)
            except ValueError as exc:
                raise AllocationError(str(exc)) from exc
            for dst, dw, src, uw in moves:
                if kernel.regs[dst].width > 1:
                    candidates.append((0, src, dst, dw))
                else:
                    candidates.append((1, dst, src, uw))

    groups = incoming_groups(kernel, excluded)
    for words in _lanes(kernel, candidates, excluded, pins, limits, forbidden):
        if groups and (phi := incoming_aliases(groups, pins, words)):
            shared = words | phi
            if whole := _whole_copies(copies, excluded, last, pins, shared):
                yield shared | whole
            yield shared
        if copies and (whole := _whole_copies(copies, excluded, last, pins, words)):
            yield words | whole
        yield words
