"""Improve source-bank demand of a legal coloring, keeping the register window."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
from itertools import islice

from .allocation_analysis import AllocationError
from .allocation_banks import evaluate_banks
from .allocation_collectors import CollectorDemand
from .render import render


def _measure(source, ids, reuse, required, import_physical):
    """Bind every expanded issue slot against the same catalog as the encoder."""
    from assembler import MatchError, ReuseConstraintError, import_sass

    try:
        machine = (import_physical or import_sass)(source)
    except (MatchError, SyntaxError) as exc:
        raise AllocationError(str(exc)) from exc
    plan, valid = None, True
    if required:
        from .reuse import ReuseError, resolve
        try:
            plan = machine.plan_reuse(required_reuse=resolve(required, ids), add=bool(reuse),
                                      prefer_yield=reuse == "balanced")
        except (ReuseConstraintError, ReuseError):
            # Recoloring may rescue this assignment. The final scheduler
            # retains responsibility for diagnostics at the emitted PCs.
            valid = False
    if plan is None and reuse:
        plan = machine.plan_reuse(prefer_yield=reuse == "balanced")
    if plan is not None:
        machine = plan.function
    return machine, evaluate_banks(machine, reuse_plan=plan), valid


class _Demand:
    """Read terms affected by each possible parity flip.

    Wide aligned groups have fixed parity at every word. Only unpinned
    scalar GPRs can change a term. A term counts once per distinct word,
    even when several slots broadcast the same operand.
    """

    def __init__(self):
        self.terms = defaultdict(set)
        self.weights = defaultdict(lambda: [0, 0, 0])

    def add(self, words, kind):
        # A movable word is a vreg name, a fixed one its physical number.
        variables = tuple(sorted(v for v in words if isinstance(v, str)))
        if len(words) < 2 or not variables:
            return
        fixed_even = sum(isinstance(v, int) and not v & 1 for v in words)
        key = (len(words), fixed_even, variables)
        for v in variables:
            self.terms[v].add(key)
        self.weights[key][kind] += 1

    def delta(self, colors, flips):
        cold = hot = potential = 0
        affected = set()
        for v in flips:
            affected.update(self.terms.get(v, ()))
        for key in affected:
            count, fixed, variables = key
            before = after = fixed
            for v in variables:
                n = colors[v]
                before += 1 - (n & 1)
                after += 1 - (flips.get(v, n) & 1)
            if before == after or before + after == count:
                continue  # the same two bank counts in either order
            cost = max(after, count - after) - max(before, count - before)
            a, b, c = self.weights[key]
            cold += cost * a
            hot += cost * b
            potential += cost * c
        return cold, hot, potential


def _owners(kernel, graph, colors):
    owners = {}
    for inst in kernel.instructions:
        mapping = owners[inst.id] = {}
        # A last-use source can share a number with a destination. In that
        # case this PC reads the source, before overwriting the destination.
        for name in inst.defs + inst.uses:
            v = graph.root[name]
            reg = graph.regs[v]
            if reg.file == "R":
                for n in range(colors[v], colors[v] + reg.width):
                    mapping[n] = v if reg.width == 1 and v not in graph.pins else n
    return owners


def _demand(owners, machine, ids, initial, reuse):
    model = _Demand()
    for site, row in zip(ids, initial.instructions, strict=True):
        owner = owners[site]
        words = row.even + row.odd
        model.add([owner.get(n, n) for n in words], 0)
        if reuse:
            model.add([owner.get(n, n) for n in words if n not in row.reused], 1)

    collector = CollectorDemand(model)
    if reuse:
        collector.scan(machine, ids, owners, initial)
    return model, collector


def _swap_component(graph, occupied, first, a, b, attempted):
    """Exchange two colors on a connected component of the induced subgraph."""
    if (first, b) in attempted:
        return None
    flips = {first: b}
    pending = [first]
    while pending:
        v = pending.pop()
        target = flips[v]
        for n in occupied[target] & graph.edges[v]:
            if n in flips:
                continue
            if n in graph.pins or graph.regs[n].width != 1:
                attempted.update(flips.items())
                return None
            flips[n] = a if target == b else b
            pending.append(n)
    # Every member induces this same exchange. On long chains a single
    # component may otherwise be traversed and scored hundreds of times.
    attempted.update(flips.items())
    return flips


def _moves(graph, colors, occupied, v, candidates, attempted, limit):
    options = candidates
    while options:
        bit = options & -options
        options -= bit
        n = bit.bit_length() - 1
        if occupied[n].isdisjoint(graph.edges[v]):
            yield {v: n}
            return
    # A full register window can still admit a legal parity exchange.
    # Center a bounded search around each vreg's own word, so long
    # cliques do not all compete for the lowest few registers.
    start = 0
    if limit and candidates.bit_count() > limit:
        start = (colors[v] - limit) % len(occupied)
    lower = candidates & ((1 << start) - 1)
    for options in (candidates ^ lower, lower):
        while options:
            bit = options & -options
            options -= bit
            swap = _swap_component(graph, occupied, v, colors[v], bit.bit_length() - 1, attempted)
            if swap:
                yield swap


def _window(graph, colors):
    # The ELF builder rounds (highest word + 1 + two reserved words)
    # to a multiple of eight. Keep any extra color within that allocation.
    used = max((base + graph.regs[v].width for v, base in colors.items()
                if graph.regs[v].file == "R"), default=0)
    return ((used + 9) // 8) * 8 - 2


def _improve(model, graph, assigned, domains, window, *, limit=None):
    colors = assigned.copy()
    # Index every word of each live range, including the high words of
    # tuples. Only scalar GPRs can move during the search.
    occupied = [set() for _ in range(window)]
    for v, base in colors.items():
        reg = graph.regs[v]
        if reg.file == "R":
            for n in range(base, base + reg.width):
                occupied[n].add(v)
    order = sorted(model.terms, key=lambda v: (-len(model.terms[v]), v))
    even = sum(1 << n for n in range(0, window, 2))
    opposite = (even << 1, even)
    attempted = set()
    for _ in range(4):
        changed = False
        for v in order:
            candidates = domains[v] & opposite[colors[v] & 1]
            best, chosen = (0, 0, 0), None
            moves = _moves(graph, colors, occupied, v, candidates, attempted, limit)
            for move in islice(moves, limit):
                cold, hot, potential = model.delta(colors, move)
                key = (hot + cold, potential, len(move))
                if cold <= 0 and hot <= 0 and key < best:
                    best, chosen = key, move
            if chosen:
                for name, base in chosen.items():
                    occupied[colors[name]].remove(name)
                    occupied[base].add(name)
                colors.update(chosen)
                attempted.clear()
                changed = True
        if not changed:
            break
    return colors


def _preserve_copies(kernel, graph, assigned, domains, proposal, model, window, ids, proposed_ids):
    """Retry without moving the operands that reintroduced physical MOVs."""
    restored = Counter(proposed_ids) - Counter(ids)
    fixed = {}
    for inst in kernel.instructions:
        if inst.id in restored:
            for name in inst.defs + inst.uses:
                v = graph.root[name]
                if assigned[v] != proposal[v]:
                    fixed[v] = assigned[v]
    if not fixed:
        return assigned
    # Pin the old colors both as individual moves and as potential
    # occupants of an exchange component. All other terms can still improve.
    frozen = replace(graph, pins=graph.pins | fixed)
    masks = domains | {v: 1 << base for v, base in fixed.items()}
    return _improve(model, frozen, assigned, masks, window)


def balance(kernel, graph, assigned, domains, reuse, required=None, *,
            frame_size=0, import_physical=None):
    def emit(colors):
        return render(kernel, graph.bindings(colors), frame_size=frame_size)

    source, ids = emit(assigned)
    machine, initial, valid = _measure(source, ids, reuse, required, import_physical)
    owners = _owners(kernel, graph, assigned)
    model, collector = _demand(owners, machine, ids, initial, reuse or bool(required))
    window = _window(graph, assigned)
    proposal = _improve(model, graph, assigned, domains, window)
    if collector.terms and not required:
        # Correct for gains or losses of optional hits before the one
        # full rebind. A proposal that lost too much reuse can restart
        # the second search from the original legal assignment.
        changes = {v: n for v, n in proposal.items() if assigned[v] != n}
        if changes and collector.delta(assigned, changes)[1] > 0:
            proposal = assigned
        # Limit extra exchange scoring when hundreds of live GPRs fill
        # the register window. Free direct moves always come first.
        proposal = _improve(collector, graph, proposal, domains, window, limit=16)
    if proposal != assigned:
        source, proposed_ids = emit(proposal)
        if valid and len(proposed_ids) > len(ids):
            # An incidental lane identity may disappear when a scalar
            # changes banks. Avoid discarding unrelated improvements.
            proposal = _preserve_copies(kernel, graph, assigned, domains, proposal, model,
                                        window, ids, proposed_ids)
            if proposal == assigned:
                return assigned, initial, initial
            source, proposed_ids = emit(proposal)
            if len(proposed_ids) > len(ids):
                return assigned, initial, initial
        # Rebind the complete proposal. A changed parity may open or close
        # a reuse opportunity across an intervening instruction.
        _, final, feasible = _measure(source, proposed_ids, reuse, required, import_physical)
        if feasible and not valid:
            return proposal, initial, final
        if (feasible and len(final.instructions) <= len(initial.instructions)
                and final.cycles <= initial.cycles and final.hot_cycles <= initial.hot_cycles
                and final.conflicts <= initial.conflicts and final.hot_conflicts <= initial.hot_conflicts
                and final.cycles + final.hot_cycles < initial.cycles + initial.hot_cycles):
            return proposal, initial, final
    if not valid:
        # Explicit marks take precedence over the performance heuristic.
        from .allocation_reuse import repair
        candidate = repair(machine, ids, owners, required, graph, assigned, domains, window)
        if candidate is not None and candidate != proposal:
            _, final, feasible = _measure(*emit(candidate), reuse, required, import_physical)
            if feasible:
                return candidate, initial, final
    return assigned, initial, initial
