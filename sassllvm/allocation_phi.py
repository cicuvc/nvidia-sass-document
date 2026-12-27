"""Prove equality of PHI inputs copied to different successors."""

from __future__ import annotations

from collections import defaultdict


def incoming_groups(kernel, excluded):
    """Find snapshots fed by the same local value on every incoming edge.

    The lowering pass gives each PHI a temporary. In a loop with an exit,
    the loop PHI and the exit PHI can receive identical snapshots both
    initially and at the latch. Comparing just one edge would be unsound.
    """
    if len(kernel.blocks) < 2 or not any(i.copy and i.origin == "PHI" for i in kernel.instructions):
        return ()
    preds = defaultdict(set)
    definitions, uses, end = defaultdict(list), defaultdict(list), {}
    for b in kernel.blocks:
        end[b.id] = next((n for n, i in enumerate(b.instructions) if i.effect == "branch"),
                         len(b.instructions))
        for target in b.successors:
            preds[target].add(b.id)
        for pos, inst in enumerate(b.instructions):
            for v in inst.defs:
                definitions[v].append((b.id, pos, inst))
            for v in inst.uses:
                uses[v].append((b.id, pos, inst))

    def phi(inst):
        return inst.copy and inst.origin == "PHI" and not inst.early

    classes = defaultdict(list)
    for temp, defs in definitions.items():
        if len(uses[temp]) != 1:
            continue
        block, use_pos, use = uses[temp][0]
        if not phi(use) or block == kernel.blocks[0].id or use_pos >= end[block]:
            continue
        if len(defs) != len(preds[block]) or {b for b, _, _ in defs} != preds[block]:
            continue
        sources = []
        for b, pos, op in defs:
            if not phi(op) or pos >= end[b]:
                break
            src, = op.uses
            # A local single definition dominates every snapshot. No
            # intervening write can change the value between copies.
            if src in excluded or len(definitions[src]) != 1:
                break
            owner, start, _ = definitions[src][0]
            if owner != b or start >= pos:
                break
            sources.append((b, src))
        else:
            classes[tuple(sources)].append(temp)

    groups = []
    for sources, members in classes.items():
        if len(members) < 2:
            continue
        # On a backedge consume every old value before the first new
        # snapshot. A source itself may join only if born later too.
        old, first = {}, {}
        for temp in members:
            block, pos, _ = uses[temp][0]
            old[block] = max(old.get(block, -1), pos)
            for b, pos, _ in definitions[temp]:
                first[b] = min(first.get(b, pos), pos)
        if any(old.get(b, -1) >= first[b] for b, _ in sources):
            continue
        eligible = [src for b, src in sources if old.get(b, -1) < definitions[src][0][1]]
        groups.append(members + eligible)
    return groups


def incoming_aliases(groups, pins, words):
    """Keep one representative per compatible pinned group."""
    blocked = words.keys() | {parent for parent, _ in words.values()}
    aliases = {}
    for group in groups:
        members = [v for v in group if v not in blocked]
        distinct = len({pins[v] for v in members if v in pins}) > 1
        by_pin = defaultdict(list)
        for v in members:
            by_pin[pins.get(v) if distinct else None].append(v)
        for part in by_pin.values():
            if len(part) > 1:
                blocked.update(part)
                aliases.update((v, (part[0], 0)) for v in part[1:])
    return aliases
