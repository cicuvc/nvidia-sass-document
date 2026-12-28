"""Propose block-local aliases for pure copies and slices of aligned tuples."""

from __future__ import annotations

from collections import defaultdict

from .allocation_analysis import AllocationError, tie_roots
from .allocation_pack import in_place, incoming_scalars
from .allocation_phi import PHI_SAVE, incoming_aliases, phi_groups
from .render import word_moves


def split_preference(current, candidate, regs):
    """Prefer direct lane proofs when estimating the benefit of a split.

    A spill can separate an extraction from the PACK that consumes it.
    Reconsider the larger group after rewriting, when both copies are
    known to survive. Retain it here if hard pins require it.
    """
    def has_pair(groups):
        return any(regs[v].width == 2 and regs[parent].width == 4
                   for v, (parent, _) in groups.items())

    if not current or (has_pair(current) and not has_pair(candidate)):
        return candidate
    return current


def pinned_aliases(aliases, pins, regs):
    """Keep only proven equalities that can resolve a hard pin overlap."""
    owners, required = {}, {}
    for v, (parent, offset) in aliases.items():
        if v not in pins:
            continue
        if parent in pins:
            required[v] = aliases[v]
        # A scalar and a pinned pair can overlap at the pair's second word.
        for lane in range(offset, offset + regs[v].width):
            other = owners.setdefault((parent, lane), v)
            if other != v:
                required[v], required[other] = aliases[v], aliases[other]
    return required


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


def _subpairs(regs, candidates, excluded, aliases, packs, bind):
    """Recognize a pair repacked from words 0–1 or 2–3 of one quadruple."""
    extracts = {scalar: (vector, lane) for kind, scalar, vector, lane in candidates
                if kind == 1 and vector not in excluded and regs[vector].width == 4}
    pairs = {}
    for scalar, (vector, lane) in packs.items():
        if regs[vector].width == 2 and scalar in extracts:
            pairs.setdefault(vector, [None, None])[lane] = extracts[scalar]
    slices = {}
    for pair, (lo, hi) in pairs.items():
        if lo is None:
            continue
        parent, start = lo
        if start % 2 or hi != (parent, start + 1) or not bind(pair, parent, start):
            continue
        slices[pair] = (parent, start)
    if slices:
        # Each alias points straight to its complete storage group, including
        # any later reads which extract a scalar from the repacked pair.
        result = aliases | slices
        for scalar, (vector, lane) in aliases.items():
            if vector in slices:
                parent, start = slices[vector]
                result[scalar] = parent, start + lane
        return result


def _fits(base, width, limits, forbidden):
    return (base >= 0 and base % width == 0 and base + width <= limits["R"]
            and not (forbidden["R"] & (((1 << width) - 1) << base)))


def _exit_aliases(views, regs, pins, limits, forbidden):
    """A hard location for one exit word need not constrain all its peers."""
    aliases, taken = {}, set()
    for snapshot, src, lanes in views:
        if snapshot in taken or not taken.isdisjoint(lanes):
            continue
        base = pins.get(snapshot, pins.get(src))
        if base is None:
            width = regs[snapshot].width
            # Only pins that can anchor the entire tuple are useful here.
            possible = {pins[v] - off for v, off in lanes.items() if v in pins
                        and _fits(pins[v] - off, width, limits, forbidden)}
            if len(possible) == 1:
                base, = possible
        members = {v: (snapshot, off) for v, off in lanes.items()
                   if v not in pins or pins[v] - off == base}
        if members:
            aliases.update(members)
            taken.update(members)
            taken.add(snapshot)
    return aliases


def _lanes(kernel, candidates, excluded, pins, limits, forbidden):
    # Give assembly of an output vector priority over extraction from an
    # input vector. A scalar can name just one lane of one physical tuple.
    fixed, aliases, packs = pins.copy(), {}, {}

    def bind(child, vector, lane):
        if child in fixed:
            base = fixed[child] - lane
            width = kernel.regs[vector].width
            if fixed.get(vector, base) != base or not _fits(base, width, limits, forbidden):
                return False
            fixed[vector] = base
        return True

    for kind, scalar, vector, lane in sorted(candidates, key=lambda c: c[0]):
        if (scalar in aliases or scalar in excluded or vector in excluded
                or not bind(scalar, vector, lane)):
            continue
        aliases[scalar] = (vector, lane)
        if kind == 0:
            packs[scalar] = (vector, lane)
    if packs and (slices := _subpairs(kernel.regs, candidates, excluded, aliases, packs, bind)):
        yield slices
    if aliases:
        yield aliases
        if packs and (overlay := in_place(kernel, aliases, packs, pins)):
            yield overlay
    if packs and packs != aliases:
        # Extraction can extend the whole input vector across many scalar
        # operations. Release it while still building the output in place.
        yield packs
    yield {}


def proposals(kernel, pins, limits, forbidden, *, across=True):
    """Yield (storage map, crosses PACK edge), ending with plain coloring.

    The storage map names each member's parent and first word. Repeated
    definitions, ties and reads before definition rule out local aliases.
    Cross-block transfers require a separate predecessor proof.
    """
    if not any(i.copy or i.word_copies for i in kernel.instructions):
        yield {}, False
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
            # An early save deliberately overlaps the value it preserves.
            # Sharing their storage here would undo the proposed split.
            if inst.copy and not inst.early and inst.origin != PHI_SAVE:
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

    groups, results = phi_groups(kernel, excluded)
    views = _exit_aliases(results, kernel.regs, pins, limits, forbidden)
    # Try optional edge copies first. If they do not fit, keep the
    # existing block-local preferences for spill selection.
    incoming = incoming_scalars(kernel, candidates, excluded) if across else set()

    def layouts():
        # Keep a single parent per value. If the extra lifetime of a
        # complete tuple does not fit, retry ordinary local word aliases.
        for shared in ((views, {}) if views else ({},)):
            occupied = shared.keys() | {parent for parent, _ in shared.values()}
            for crossing in ((True, False) if incoming else (False,)):
                blocked = (excluded - incoming if crossing else excluded) | occupied
                for words in _lanes(kernel, candidates, blocked, pins, limits, forbidden):
                    if not crossing or not incoming.isdisjoint(words):
                        yield words | shared, crossing

    for words, crossing in layouts():
        if groups and (phi := incoming_aliases(groups, pins, words)):
            shared = words | phi
            if whole := _whole_copies(copies, excluded, last, pins, shared):
                yield shared | whole, crossing
            yield shared, crossing
        if copies and (whole := _whole_copies(copies, excluded, last, pins, words)):
            yield words | whole, crossing
        yield words, crossing
