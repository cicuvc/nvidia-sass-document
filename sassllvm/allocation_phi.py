"""Index ordered PHI transfers and prove equality of their incoming values."""

from __future__ import annotations

from collections import defaultdict

from .render import word_moves


PHI_SAVE = "PHI_SAVE"


def phi_copy(inst):
    return inst.copy and inst.origin == "PHI" and not inst.early


class PhiSites:
    """Index the actual ordered stream, including any pressure rewrites."""

    def __init__(self, kernel):
        self.kernel = kernel
        self.entry = kernel.blocks[0].id
        self.preds, self.succs = defaultdict(set), {}
        self.defs, self.uses = defaultdict(list), defaultdict(list)
        self.end, self.tied = {}, set()
        for b in kernel.blocks:
            self.end[b.id] = next((n for n, i in enumerate(b.instructions) if i.effect == "branch"),
                                  len(b.instructions))
            self.succs[b.id] = set(b.successors)
            for target in b.successors:
                self.preds[target].add(b.id)
            for pos, inst in enumerate(b.instructions):
                for v in inst.defs:
                    self.defs[v].append((b.id, pos, inst))
                for v in inst.uses:
                    self.uses[v].append((b.id, pos, inst))
                for d, u in inst.ties:
                    self.tied.update((inst.defs[d], inst.uses[u]))

    def snapshots(self):
        for temp, defs in self.defs.items():
            if len(self.uses[temp]) != 1:
                continue
            block, pos, use = self.uses[temp][0]
            if not phi_copy(use) or block == self.entry or pos >= self.end[block]:
                continue
            if len(defs) != len(self.preds[block]) or {b for b, _, _ in defs} != self.preds[block]:
                continue
            if all(phi_copy(op) and n < self.end[b] and (b != block or n > pos)
                   for b, n, op in defs):
                yield temp, block, pos

    def _local_value(self, v, latch, exit_block):
        """Every use sees this definition and dies within the two blocks."""
        if v in self.tied or len(self.defs.get(v, ())) != 1:
            return False
        owner, start, _ = self.defs[v][0]
        if owner not in (latch, exit_block) or start >= self.end[owner]:
            return False
        return all(pos > start if block == owner else owner == latch and block == exit_block
                   for block, pos, _ in self.uses[v])

    def _projection(self, inst, lanes):
        """Return a contiguous aligned slice of the immutable source, if any."""
        if inst.copy and not inst.early:
            return lanes.get(inst.uses[0])
        if not inst.word_copies:
            return None
        offsets = set()
        for _, dw, src, sw in word_moves(inst, self.kernel.regs):
            if src not in lanes:
                return None
            offsets.add(lanes[src] + sw - dw)
        if len(offsets) == 1:
            base, = offsets
            if base % self.kernel.regs[inst.defs[0]].width == 0:
                return base
        return None

    def exit_views(self, temp, header, read, latch, src):
        """Share a latch snapshot with its immutable result on the exit edge.

        In the latch, the old snapshot must die before the result is born.
        The other successor has no bypass and cannot redefine the snapshot.
        All accepted copies, including single-input LCSSA transfers, preserve
        the exact word at its original offset. No value escapes this region.
        """
        if len(self.succs[latch]) != 2 or self.kernel.regs[src].file != "R":
            return
        other, = self.succs[latch] - {header}
        if (other == self.entry or self.preds[other] != {latch}
                or other in self.preds[header] or not self._local_value(src, latch, other)):
            return
        owner, start, _ = self.defs[src][0]
        if owner != latch or (header == latch and read >= start):
            return

        lanes, pending = {src: 0}, [src]
        used_on_exit = False
        while pending:
            for block, _, inst in self.uses[pending.pop()]:
                used_on_exit |= block == other
                offset = self._projection(inst, lanes)
                if offset is None:
                    continue
                dst, = inst.defs
                if dst not in lanes and dst != temp and self._local_value(dst, latch, other):
                    lanes[dst] = offset
                    pending.append(dst)
        if used_on_exit:
            return lanes


def phi_groups(kernel, excluded):
    """Find equivalent snapshots and exact word views of escaping results."""
    if len(kernel.blocks) < 2 or not any(phi_copy(i) for i in kernel.instructions):
        return (), ()
    sites = PhiSites(kernel)
    definitions, uses = sites.defs, sites.uses
    classes = defaultdict(list)
    views = []
    for temp, block, read in sites.snapshots():
        defs = definitions[temp]
        if len(defs) > 1:
            for b, _, op in defs:
                src, = op.uses
                if lanes := sites.exit_views(temp, block, read, b, src):
                    views.append((temp, src, lanes))

        # A pair of snapshots with a bypass must agree on *all* inputs.
        sources = []
        for b, pos, op in defs:
            src, = op.uses
            if src in excluded or len(definitions.get(src, ())) != 1:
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
    return groups, views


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
