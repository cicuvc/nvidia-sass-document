"""Choose a preservation copy for two loop-carried PHIs after local ordering."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import NamedTuple

from .allocation_analysis import AllocationError, RegisterPressureError, tie_roots
from .allocation_phi import PHI_SAVE, PhiSites, phi_copy
from .lower import _copy

_MAX_TRIALS = 12


@dataclass(frozen=True)
class PhiSplit:
    block: str             # insertion block
    loop: tuple[str, ...]  # header through latch, in execution order
    header: str            # PHI read site at the start of the iteration
    current: str           # old value of the first PHI
    incoming: str          # its snapshot, updated on the backedge
    update: str            # site defining the next value
    target: str            # second PHI's snapshot, fed by current
    save: str              # synthetic site and vreg with the original class
    before: str            # insert before this selected site
    rewritten: tuple[str, ...]


def _cycle(index, header):
    """Every iteration must visit these blocks once, with no side entrances."""
    path = [header]
    while header not in index.succs[path[-1]]:
        if len(index.succs[path[-1]]) != 1:
            return ()
        successor, = index.succs[path[-1]]
        if (successor == index.entry or successor in path
                or index.preds[successor] != {path[-1]}):
            return ()
        path.append(successor)
    return tuple(path)


def windows(kernel, pins, protected):
    """Find legal save locations for two PHIs carried by the same loop."""
    if len(kernel.blocks) < 2 or not any(phi_copy(i) for i in kernel.instructions):
        return
    index = PhiSites(kernel)
    blocks = {b.id: b.instructions for b in kernel.blocks}
    incoming = defaultdict(dict)
    for v, b, n in index.snapshots():
        if (kernel.regs[v].file == "R" and blocks[b][n].id not in protected
                and all(i.id not in protected for _, _, i in index.defs[v])):
            incoming[b][v] = n
    occupied = kernel.regs.keys() | {i.id for i in kernel.instructions} | pins.keys() | protected
    for header, reads in incoming.items():
        if len(reads) > 1 and (path := _cycle(index, header)):
            yield from _loop_windows(index, path, blocks, reads, pins, protected, occupied)


def _loop_windows(index, path, blocks, reads, pins, protected, occupied):
    """The update may clobber current while a second PHI still needs it.

    Preserve current after the second PHI's last read and before the
    clobber. Real interference and pin checks decide where it lives.
    """
    code, offsets = [], {}
    for block in path:
        offsets[block] = len(code)
        code.extend(blocks[block])

    def local(value, start):
        # The header definition dominates every read, with no escape.
        return (value not in index.tied and len(index.defs[value]) == 1
                and all(b in offsets and n < index.end[b] and offsets[b] + n > start
                        for b, n, _ in index.uses[value]))

    for temp, read in reads.items():
        current, = code[read].defs
        if current in pins or not local(current, read):
            continue
        latch = path[-1]
        _, back, transfer = next(row for row in index.defs[temp] if row[0] == latch)
        new, = transfer.uses
        if new in index.tied or len(index.defs[new]) != 1:
            continue
        owner, n, update = index.defs[new][0]
        if (owner not in offsets or n >= index.end[owner] or update.effect != "pure"
                or update.copy or update.early or update.ties or update.id in protected
                or any(s.lstrip().startswith("@") for s in update.text.split(";"))):
            continue
        cut = offsets[owner] + n
        if not read < cut < offsets[latch] + back:
            continue

        # Preserve the update's own operands. Redirect *every* subsequent
        # read, including repeated operands and intermediate arithmetic.
        later = [i for i in code[cut + 1:] if current in i.uses]
        sends = [i for i in later if phi_copy(i)]
        if (len(sends) != 1 or any(i.ties or i.effect != "pure" or i.id in protected
                                  for i in later)):
            continue
        target, = sends[0].defs
        if target == temp or target not in reads:
            continue
        other = reads[target]
        previous, = code[other].defs
        if not local(previous, other):
            continue
        last = max((offsets[b] + n for b, n, _ in index.uses[previous]), default=other)
        first = max(offsets[owner], read + 1, last + 1)
        if first > cut:
            continue
        # Earlier placements stay in the same straight-line arithmetic
        # region. Never insert into an inline sequence or a locked region.
        for n in range(cut - 1, first - 1, -1):
            if code[n].effect != "pure" or code[n].id in protected or code[n].origin == PHI_SAVE:
                first = n + 1
                break

        save = f".phi.save.{current}"
        if save in occupied:
            continue
        record = PhiSplit(owner, path, code[read].id, current, temp, update.id, target, save, update.id,
                          tuple(i.id for i in later))
        yield record, code[first:cut + 1]


def _rewrite(kernel, splits):
    """Apply the entire group against the same unmodified instruction IDs."""
    regs = kernel.regs.copy()
    insert, rename = defaultdict(list), defaultdict(dict)
    for split in splits:
        regs[split.save] = regs[split.current]
        insert[split.before].append(_copy(split.save, split.save, split.current, regs, origin=PHI_SAVE))
        for site in split.rewritten:
            rename[site][split.current] = split.save

    def rewrite(block):
        for inst in block.instructions:
            yield from insert.get(inst.id, ())
            if names := rename.get(inst.id):
                inst = replace(inst, uses=tuple(names.get(v, v) for v in inst.uses))
            yield inst

    return replace(kernel, regs=regs, blocks=tuple(
        replace(b, instructions=tuple(rewrite(b))) for b in kernel.blocks))


def _placements(group, compiled):
    """Nominate up to three joint layouts, deduplicated by insertion site."""
    stalls = {}
    if compiled is not None:
        # Only the final issue in a template can precede a save.
        stalls = {site: op.controls["stall"] for site, op in
                  zip(compiled.ids, compiled.machine.instructions, strict=True)}

    def positions(record, window):
        # Choose each gap independently. Prefer the overwrite if there
        # is no existing stall to fill. Never split a selected template.
        gap, n = max(((stalls.get(i.id, 0), n) for n, i in enumerate(window[:-1])),
                     default=(0, 0))
        middle = replace(record, before=window[n + 1].id) if gap > 1 else record
        return record, middle, replace(record, before=window[0].id)

    variants = zip(*(positions(*pair) for pair in group), strict=True)
    return dict.fromkeys(variants)


def _fits(a, base):
    """Pressure after a local spill excludes the words moved to memory."""
    return (a.frame_size <= base.frame_size
            and a.spills.keys() <= base.spills.keys()
            and a.predicate_spills.keys() <= base.predicate_spills.keys()
            and set(a.rematerialized) <= set(base.rematerialized)
            and all(a.usage[f] <= base.usage[f] for f in a.usage)
            and all(a.pressure[f] <= base.pressure[f] or
                    (f == "R" and a.frame_size < base.frame_size) for f in a.pressure))


class _Cost(NamedTuple):
    frame: int
    transfers: int
    stalls: int
    issues: int
    hot_conflicts: int
    conflicts: int
    writeback: int
    registers: int
    total_issues: int
    total_stalls: int

    def improves(self, base):
        return ((self.frame, self.transfers) < (base.frame, base.transfers)
                and self.stalls <= base.stalls
                and self.issues < base.issues and self.total_issues <= base.total_issues)


def _cost(compiled, path):
    """Count physical slots, including padding, in all blocks of the loop."""
    a, machine = compiled.allocation, compiled.machine
    ops = machine.instructions
    labels = [machine.labels[b.id] for b in a.kernel.blocks] + [len(ops)]
    blocks = set(path)
    pcs, copies = [], set()
    for n, b in enumerate(a.kernel.blocks):
        if b.id in blocks:
            pcs.extend(range(labels[n], labels[n + 1]))
            copies.update(i.id for i in b.instructions if i.origin in ("PHI", PHI_SAVE))
    moves = sum(compiled.ids[pc] in copies for pc in pcs)
    stalls = sum(ops[pc].controls["stall"] for pc in pcs)
    rows = [a.banks.instructions[pc] for pc in pcs] if a.banks else ()
    return _Cost(a.frame_size, moves, stalls, len(pcs), sum(i.hot_conflicts for i in rows),
                 sum(i.conflicts for i in rows), a.writeback.conflicts if a.writeback else 0,
                 a.usage["R"], len(ops), sum(i.controls["stall"] for i in ops))


def _place(kernel, requested, pins, protected):
    """Check hard requests against the actual order after all other edits."""
    if not isinstance(requested, Mapping) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in requested.items()):
        raise ValueError("phi_saves must map PHI read IDs to insertion site IDs")
    tie_roots(kernel)
    missing = set(requested)
    chosen = []
    for record, window in windows(kernel, pins, protected):
        if record.header not in requested:
            continue
        before = requested[record.header]
        if not any(i.id == before for i in window):
            raise AllocationError(f"{record.header}: {before} is outside the PHI save window")
        chosen.append(replace(record, before=before))
        missing.remove(record.header)
    if missing:
        raise AllocationError(f"no eligible PHI save for {sorted(missing)}")
    return _rewrite(kernel, chosen), chosen


def optimize(kernel, compile_once, pins, protected, automatic, requested):
    """Try each loop jointly, dividing rejected groups within a fixed budget."""
    accepted = []
    if requested is not None:
        kernel, accepted = _place(kernel, requested, pins, protected)

    def checked(selected):
        image = compile_once(selected)
        for record in accepted:
            if record.save not in image.ids:
                raise AllocationError(f"{record.header}: PHI save was eliminated")
        return image

    try:
        compiled = checked(kernel)
    except RegisterPressureError as exc:
        # A different interference graph can fit the same hard limit
        # before ordering retries or local-memory relief are necessary.
        if not automatic or exc.file != "R":
            raise
        compiled, failure = None, exc
    groups = defaultdict(list)
    if automatic:
        for record, window in windows(kernel, pins, protected):
            groups[record.loop].append((record, window))

    remaining = _MAX_TRIALS
    pending = deque(groups.values())
    while pending and remaining:
        group = pending.popleft()
        path = group[0][0].loop
        base = best = _cost(compiled, path) if compiled else None
        if compiled and not compiled.allocation.spills:
            # Even the smallest surviving save issues one MOV per word.
            if base.transfers <= min(kernel.regs[s.current].width for s, _ in group):
                continue
        winner = None
        for splits in _placements(group, compiled):
            if not remaining:
                break
            remaining -= 1
            trial = _rewrite(kernel, splits)
            try:
                image = checked(trial)
            except ValueError:
                # A longer live range can exceed the limit or invalidate
                # a hard reuse slot. Preserve the original diagnostic.
                continue
            if compiled and not _fits(image.allocation, compiled.allocation):
                continue
            if any(s.save not in image.ids for s in splits):
                continue
            cost = _cost(image, path)
            if (base is None or cost.improves(base)) and (best is None or cost < best):
                winner = trial, image, splits
                best = cost
        if winner:
            kernel, compiled, splits = winner
            accepted.extend(splits)
        elif len(group) > 1:
            mid = len(group) // 2
            pending.extend((group[:mid], group[mid:]))
    if compiled is None:
        raise failure
    if accepted:
        compiled = replace(compiled, allocation=replace(compiled.allocation, phi_splits=tuple(accepted)))
    return compiled
