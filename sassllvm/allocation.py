"""Physical register assignment for sm_120 selected machine instructions."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from heapq import heapify, heappop, heappush
from typing import TYPE_CHECKING

from .allocation_analysis import (
    LIMITS, AllocationError, Interference, LiveConflict, RegisterPressureError, analyze,
)
from .allocation_banks import BankReport
from .allocation_phi import PHI_SAVE
from .allocation_words import pinned_aliases, proposals, split_preference
from .constraints import merge_constraints
from .model import Kernel
from .render import coalesced_parts

if TYPE_CHECKING:
    from .allocation_writeback import WritebackReport
    from .phi_split import PhiSplit

_PRIVATE_FRAME_LIMIT = 512 * 1024


@dataclass
class Allocation:
    kernel: Kernel
    bindings: dict[str, int]  # vreg -> first physical word
    pressure: dict[str, int]  # maximum number of simultaneously required words
    peak_at: dict[str, str]  # one witness per nonempty register file
    usage: dict[str, int]  # highest physical number + 1, before ELF rounding
    frame_size: int = 0
    spills: dict[str, int] = field(default_factory=dict)
    rematerialized: tuple[str, ...] = ()
    banks: BankReport | None = None
    initial_banks: BankReport | None = None
    coalesced: tuple[str, ...] = ()
    predicate_spills: dict[str, str] = field(default_factory=dict)
    coalesced_words: dict[str, tuple[int, ...]] = field(default_factory=dict)
    word_aliases: dict[str, tuple[str, int]] = field(default_factory=dict)
    copy_aliases: dict[str, str] = field(default_factory=dict)
    writeback: WritebackReport | None = None
    initial_writeback: WritebackReport | None = None
    phi_splits: tuple[PhiSplit, ...] = ()


def _span(base, width):
    return ((1 << width) - 1) << base


def _blocked(occupied, width):
    """Turn an occupied-word mask into the bases it excludes for a tuple."""
    result = occupied
    for k in range(1, width):
        result |= occupied >> k
    return result


def _resources(pins, reserved, max_regs):
    if type(max_regs) is not int or not 1 <= max_regs <= LIMITS["R"]:
        raise AllocationError(f"max_regs must be in [1, {LIMITS['R']}]")
    limits = dict(LIMITS, R=max_regs)
    forbidden = dict.fromkeys(limits, 0)
    for file, words in reserved.items():
        if file not in limits:
            raise AllocationError(f"cannot reserve unknown register file {file}")
        for word in words:
            if type(word) is not int or not 0 <= word < LIMITS[file]:
                raise AllocationError(f"invalid reservation {file}{word}")
            forbidden[file] |= 1 << word
    for v, base in pins.items():
        if type(base) is not int or base < 0:
            raise AllocationError(f"{v}: invalid pin {base!r}")
    return limits, forbidden


def _domains(graph, limits, forbidden):
    """Each set bit is an allowed first register, with natural alignment."""
    domains, classes = {}, {}
    for v, reg in graph.regs.items():
        file, width = reg.file, reg.width
        limit = limits[file]
        if v in graph.pins:
            base = graph.pins[v]
            if base < 0 or base % width or base + width > limit:
                raise AllocationError(
                    f"{v}: {file}{base} requires {width} aligned words below {file}{limit}")
            if _span(base, width) & forbidden[file]:
                raise AllocationError(f"{v}: pinned group at {file}{base} overlaps a reservation")
            domains[v] = 1 << base
        else:
            if reg not in classes:
                starts = range(0, limit - width + 1, width)
                classes[reg] = sum(1 << b for b in starts) & ~_blocked(forbidden[file], width)
            domains[v] = classes[reg]
    return domains


def _assign(graph, domains, available):
    # Handle predicate pressure before the GPR allocation. New predicate
    # carriers may themselves have to be split into local-memory slots.
    classes = {f: {} for f in ("UR", "P", "R")}
    for v, mask in domains.items():
        classes[graph.regs[v].file][v] = mask
    assigned = {}
    for file, masks in classes.items():
        peak = graph.pressure[file]
        if peak > available[file]:
            site = graph.peak_at[file]
            raise RegisterPressureError(
                file, graph.peak_live[file],
                f"{site}: {file} pressure requires {peak} words, only {available[file]} available")
        assigned.update(_color(graph, masks))
    return assigned


def _repair(graph, domains, assigned, failed):
    """Try moving the occupants of a blocked range before resorting to spills.

    Each recursive step gives a pending vertex a legal base, freezes that
    decision, and queues all neighbors it displaced. Search only touches the
    existing colored prefix. A bounded search failure leaves it unchanged.
    Return a second flag when a search limit prevented a complete answer.
    """
    changes = {}
    budget = max(32_768, 2 * len(graph.edges[failed]))

    def place(pending):
        nonlocal budget, truncated
        if not pending:
            return True
        if budget <= 0 or len(changes) + len(pending) > level:
            truncated = True
            return False
        v = min(pending, key=lambda x: (domains[x].bit_count(), -len(graph.edges[x]), x))
        budget -= 1 + len(graph.edges[v])
        width = graph.regs[v].width
        fixed, victims = 0, {}
        for n in graph.edges[v]:
            if n in pending or (n not in assigned and n not in changes):
                continue
            size = graph.regs[n].width
            if n in changes or domains[n].bit_count() == 1:
                base = changes[n] if n in changes else assigned[n]
                fixed |= _span(base, size)
            else:
                start = assigned[n]
                for b in range(start - start % width, start + size, width):
                    victims.setdefault(b, set()).add(n)
        legal = domains[v] & ~_blocked(fixed, width)
        choices = []
        while legal:
            bit = legal & -legal
            legal ^= bit
            b = bit.bit_length() - 1
            choices.append((len(victims.get(b, ())), b))
        for _, base in sorted(choices):
            if budget <= 0:
                break
            changes[v] = base
            if place((pending - {v}) | victims.get(base, set())):
                return True
            del changes[v]
        return False

    # Try a few short chains across all legal bases before committing the
    # remaining budget to deeper evictions from the first candidate.
    for level in (4, 8, 16, 32):
        truncated = False
        if place({failed}):
            return changes, False
        if budget <= 0:
            return None, True
        if not truncated:
            return None, False
    return None, True


def _color(graph: Interference, initial: dict[str, int], attempt=0) -> dict[str, int]:
    """Prioritize scarce groups, then high-degree vertices, then the name."""
    domains = initial.copy()
    if attempt == 1:
        degree = {v: -len(graph.edges[v]) for v in domains}
    else:
        degree = {v: sum(graph.regs[n].width for n in graph.edges[v]) for v in domains}
    queue = [(mask.bit_count(), -degree[v], v) for v, mask in domains.items()]
    heapify(queue)
    assigned = {}
    while queue:
        count, _, v = heappop(queue)
        if v in assigned or domains[v].bit_count() != count:
            continue  # stale priority
        reg = graph.regs[v]
        if not count:
            changes, limited = _repair(graph, initial, assigned, v)
            if changes:
                assigned.update(changes)
                # Released words may open domains as well as close them.
                affected = set().union(*(graph.edges[x] for x in changes))
                for n in affected.difference(assigned):
                    taken = 0
                    for x in graph.edges[n]:
                        if x in assigned:
                            taken |= _span(assigned[x], graph.regs[x].width)
                    domains[n] = initial[n] & ~_blocked(taken, graph.regs[n].width)
                    heappush(queue, (domains[n].bit_count(), -degree[n], n))
                continue
            if limited and attempt < 2:
                # Diversify only on search exhaustion. First color the
                # sparse vertices early, then try the opposite packing order.
                return _color(graph, initial, attempt + 1)
            neighbors = sorted(graph.edges[v] & assigned.keys())
            raise RegisterPressureError(
                reg.file, (v, *neighbors),
                f"{v}: no available aligned {reg.file} group of {reg.width} words "
                f"after assigning {len(neighbors)} interfering values")
        chosen = domains[v] if attempt == 2 else domains[v] & -domains[v]
        base = chosen.bit_length() - 1
        assigned[v] = base
        taken = _span(base, reg.width)
        for n in graph.edges[v]:
            if n in assigned:
                continue
            reduced = domains[n] & ~_blocked(taken, graph.regs[n].width)
            if domains[n] != reduced:
                domains[n] = reduced
                heappush(queue, (reduced.bit_count(), -degree[n], n))
    return assigned


def _contract(graph, domains, copies, assigned=None):
    """Merge disjoint live ranges, optionally preserving a complete coloring."""
    owner = {v: v for v in graph.regs}
    members = {v: {v} for v in graph.regs}
    masks = domains.copy()
    colors = assigned.copy() if assigned is not None else None
    if colors is not None:
        # Preserve existing identities before trying to remove the widest copies.
        copies = sorted(copies, key=lambda pair: (colors[pair[0]] != colors[pair[1]],
                                                  -graph.regs[pair[0]].width))
    for dst, src in copies:
        d, s = owner[dst], owner[src]
        if d == s or not masks[d] & masks[s]:
            continue
        group = members[d] | members[s]
        neighbors = set().union(*(graph.edges[v] for v in group))
        if not group.isdisjoint(neighbors):
            continue
        if colors is not None:
            taken = 0
            for n in neighbors:
                taken |= _span(colors[owner[n]], graph.regs[n].width)
            legal = masks[d] & masks[s] & ~_blocked(taken, graph.regs[d].width)
            # Do not grow the highest register number just to remove a copy.
            legal &= _span(0, max(colors[s], colors[d]) + 1)
            if not legal:
                continue
            colors[s] = next((b for b in (colors[s], colors[d]) if legal & (1 << b)),
                             (legal & -legal).bit_length() - 1)
            del colors[d]
        masks[s] &= masks.pop(d)
        for v in members[d]:
            owner[v] = s
        members[s].update(members.pop(d))

    edges = {v: set() for v in masks}
    for v, adjacent in graph.edges.items():
        edges[owner[v]].update(owner[n] for n in adjacent)
    contracted = replace(graph, regs={v: graph.regs[v] for v in masks},
                         root={v: owner[r] for v, r in graph.root.items()},
                         pins={owner[v]: b for v, b in graph.pins.items()}, edges=edges)
    return contracted, colors, masks


def _coalesce(kernel, graph, assigned, domains):
    """Keep a legal solution while trying to eliminate whole PHI transfers."""
    copies, phis, saves, scalar = [], [], [], []
    for i in kernel.instructions:
        if not i.copy or i.defs[0] in graph.offsets or i.uses[0] in graph.offsets:
            continue
        d, s = graph.root[i.defs[0]], graph.root[i.uses[0]]
        if d == s:
            continue
        # Prefer merging the two backedge transfers over folding the
        # preservation copy back into its source. All remain preferences.
        if i.origin == PHI_SAVE:
            saves.append((d, s))
        else:
            copies.append((d, s))
        reg = graph.regs[d]
        if i.origin == "PHI" and reg.file == "R":
            (phis if reg.width > 1 else scalar).append((d, s))
    copies.extend(saves)
    if not copies:
        return graph, assigned, domains
    best = _contract(graph, domains, copies, assigned)
    merged, colors, _ = best
    if saves:
        # Retry the two scalar PHI chains incident on a proposed save
        # only if a transfer survived. Preserve unrelated preferences.
        endpoints = {v for pair in saves for v in pair}
        snapshots = {v for pair in scalar if not endpoints.isdisjoint(pair) for v in pair}
        affected = [pair for pair in scalar if not snapshots.isdisjoint(pair)]
        if any(merged.root[d] != merged.root[s] for d, s in affected):
            phis.extend(affected)
    if not any(merged.root[d] != merged.root[s] for d, s in phis):
        return best

    # Several PHI transfers may need to exchange colors together. Contract their
    # noninterfering copies before coloring a second time, keeping the first
    # solution's GPR limit. This preference never triggers a split or spill.
    limit = max(colors[v] + reg.width for v, reg in merged.regs.items() if reg.file == "R")
    trial, _, masks = _contract(graph, domains, phis)
    if len(trial.regs) == len(graph.regs):
        return best
    starts = {v: masks[v] & _span(0, limit - reg.width + 1)
              for v, reg in trial.regs.items() if reg.file == "R"}
    try:
        recolored = _color(trial, starts)
    except RegisterPressureError:
        return best
    layout = assigned.copy()
    for v, reg in graph.regs.items():
        if reg.file == "R":
            layout[v] = recolored[trial.root[v]]
    alternative = _contract(graph, domains, copies, layout)

    def remaining(solution, pairs):
        groups, _, _ = solution
        return sum(graph.regs[d].width for d, s in pairs if groups.root[d] != groups.root[s])

    if (remaining(alternative, phis) < remaining(best, phis)
            and remaining(alternative, copies) < remaining(best, copies)):
        return alternative
    return best


def _check_coloring(graph, domains, assigned):
    """Check all hard constraints independently of the coloring heuristics."""
    for v, base in assigned.items():
        if not domains[v] & (1 << base):
            raise AllocationError(f"internal error: {v} assigned invalid base {base}")
        end = base + graph.regs[v].width
        for n in graph.edges[v]:
            if assigned[n] < end and assigned[n] + graph.regs[n].width > base:
                raise AllocationError(f"internal error: overlapping assignments for {v} and {n}")


def _split_graph(kernel, pins, available, splittable, compatible):
    """Use ordinary ranges unless equal hard pins require shared storage."""
    try:
        return analyze(kernel, pins, available=available, splittable=splittable), {}
    except LiveConflict:
        # A preferred alias layout may already have satisfied all pins
        # but failed for lack of other registers. Keep only the necessary
        # equalities while splitting those unrelated live ranges.
        locked = pinned_aliases(compatible, pins, kernel.regs)
        if not locked:
            raise
        return analyze(kernel, pins, available=available, splittable=splittable,
                       storage_aliases=locked), locked


def _color_ranges(kernel, pins, limits, forbidden, available, rematerialize, spill, spill_predicates, *,
                  preserve_groups=False, keep=frozenset()):
    """Try preferences without spilling, retrying after any required splits."""
    splittable = {"P"} if spill_predicates else set()
    if rematerialize or spill:
        splittable.add("R")
    original, saw_aliases = kernel, False
    plans = {}
    while True:
        preferred, compatible, locked = {}, {}, {}
        for aliases, crossing in proposals(kernel, pins, limits, forbidden, across=not plans):
            try:
                if aliases:
                    graph = analyze(kernel, pins, available=available, storage_aliases=aliases)
                else:
                    graph, locked = _split_graph(kernel, pins, available, splittable, compatible)
                domains = _domains(graph, limits, forbidden)
                assigned = _assign(graph, domains, available)
                return kernel, graph, domains, assigned, aliases or locked, plans
            except AllocationError as exc:
                if crossing:
                    continue
                if aliases:
                    # A preference must never force a spill or a hard failure.
                    preferred = split_preference(preferred, aliases, kernel.regs)
                    if isinstance(exc, RegisterPressureError):
                        compatible = split_preference(compatible, aliases, kernel.regs)
                    continue
                if not isinstance(exc, RegisterPressureError):
                    raise
                file = exc.file
                if file == "UR" and "R" in plans:
                    shared = plans["R"].share_private_base()
                    if shared is not None:
                        kernel = shared
                        break
                if file not in splittable:
                    raise
                if locked:
                    preferred = compatible
                if file not in plans:
                    from .allocation_rewrite import SplitPlan
                    plans[file] = SplitPlan(kernel, graph, file, available[file],
                                            rematerialize=rematerialize, spill=spill,
                                            aliases=preferred, locked=locked, keep=keep)
                saw_aliases |= bool(preferred)
                if locked:
                    # The graph's pressure already counts these groups once.
                    preferred = {v: pair for v, pair in preferred.items()
                                 if v in graph.regs and pair[0] in graph.regs}
                kernel = plans[file].reduce(graph, exc.values, available[file], preferred,
                                            preserve_groups=preserve_groups)
                if kernel is None:
                    # An independent split may have destroyed a useful copy
                    # or lane relation. Retry once from the original ranges.
                    if saw_aliases and not preserve_groups:
                        return _color_ranges(original, pins, limits, forbidden, available,
                                             rematerialize, spill, spill_predicates,
                                             preserve_groups=True, keep=keep)
                    raise
                break


def allocate(kernel: Kernel, *, pins: dict[str, int] | None = None,
             reserved: dict[str, tuple[int, ...]] | None = None,
             max_regs: int = 254, bank_aware: bool = True, reuse: bool | str = True,
             rematerialize: bool = False, spill: bool = False,
             spill_predicates: bool = True,
             required_reuse=None, writeback_aware: bool = False,
             _writeback_timing=None, _import_physical=None, _keep_unsplit=frozenset()) -> Allocation:
    """Bind every vreg and its uses. R numbers must be below max_regs.

    A pin fixes the base of one value's group. A reservation removes individual
    words from a file throughout the kernel. Neither overrides the other.
    Splitting is attempted only if coloring fails. By default P values can
    move to GPRs. Local spilling requires spill=True. Emit the returned kernel
    with its frame_size and re-run control synthesis.
    Normalized required_reuse entries protect feasible reuse when choosing
    between colors. Scheduling performs the final hard-constraint checks.
    writeback_aware tries a limited, conditional hot-load tie-break after
    read-bank balancing. It is disabled by default.
    """
    if not isinstance(reuse, bool) and reuse != "balanced":
        raise AllocationError(f"unknown reuse policy: {reuse!r}")
    if type(writeback_aware) is not bool:
        raise AllocationError("writeback_aware must be a boolean")
    if type(spill_predicates) is not bool:
        raise AllocationError("spill_predicates must be a boolean")
    private = kernel.private_bytes
    if type(private) is not int or not 0 <= private <= _PRIVATE_FRAME_LIMIT or private % 8:
        raise AllocationError("private_bytes must be an 8-byte multiple between 0 and 512 KiB")
    if private:
        from .allocation_rewrite import _check_stack_ownership
        _check_stack_ownership(kernel)
    try:
        pins, reserved = merge_constraints(kernel, pins, reserved)
    except (TypeError, ValueError) as exc:
        raise AllocationError(str(exc)) from exc
    limits, forbidden = _resources(pins, reserved, max_regs)
    available = {f: n - (forbidden[f] & _span(0, n)).bit_count() for f, n in limits.items()}
    kernel, graph, domains, assigned, aliases, plans = _color_ranges(
        kernel, pins, limits, forbidden, available, rematerialize, spill, spill_predicates, keep=_keep_unsplit)
    splits, predicates = plans.get("R"), plans.get("P")
    if splits:
        old = graph.bindings(assigned)
        forwarded = splits.forward_reloads(kernel, graph, old, aliases)
        if forwarded is not kernel:
            kernel = forwarded
            graph = analyze(kernel, pins, available=available, storage_aliases=aliases)
            domains = _domains(graph, limits, forbidden)
            assigned = {v: old[v] for v in graph.regs}
            _check_coloring(graph, domains, assigned)
    grouped, colors, masks = _coalesce(kernel, graph, assigned, domains)
    frame_size = splits.frame_size if splits else private
    if private and frame_size > _PRIVATE_FRAME_LIMIT:
        raise AllocationError(f"private objects and spills need {frame_size} bytes, exceeding 512 KiB")
    initial = final = None
    if bank_aware and any(i.text.strip() for i in kernel.instructions):
        from .allocation_balance import balance
        colors, initial, final = balance(kernel, grouped, colors, masks, reuse, required_reuse,
                                         frame_size=frame_size, import_physical=_import_physical)
    initial_wb = writeback = None
    if writeback_aware:
        from .allocation_writeback import improve
        colors, initial_wb, writeback, observed = improve(
            kernel, grouped, colors, masks, reuse, required_reuse,
            _writeback_timing or ("conservative", None), frame_size)
        if bank_aware and observed is not None:
            final = observed
    assigned = {v: colors[grouped.root[v]] for v in graph.regs}
    _check_coloring(graph, domains, assigned)
    bindings = graph.bindings(assigned)
    usage = dict.fromkeys(LIMITS, 0)
    for v, base in assigned.items():
        reg = graph.regs[v]
        usage[reg.file] = max(usage[reg.file], base + reg.width)
    coalesced = tuple(i.id for i in kernel.instructions
                      if i.copy and bindings[i.defs[0]] == bindings[i.uses[0]])
    removed = {i.id: parts for i in kernel.instructions
               if i.word_copies and (parts := coalesced_parts(i, kernel.regs, bindings))}
    return Allocation(kernel, bindings, graph.pressure, graph.peak_at, usage,
                      banks=final, initial_banks=initial, coalesced=coalesced,
                      writeback=writeback, initial_writeback=initial_wb,
                      coalesced_words=removed,
                      word_aliases={v: pair for v, pair in aliases.items() if v in graph.offsets},
                      copy_aliases={v: pair[0] for v, pair in aliases.items() if v not in graph.offsets},
                      predicate_spills=predicates.predicate_spills if predicates else {},
                      frame_size=frame_size,
                      spills=splits.spills if splits else {},
                      rematerialized=tuple(splits.rematerialized) if splits else ())
