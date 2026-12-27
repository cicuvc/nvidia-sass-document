"""Legalize physical issue distances that do not fit the control fields."""
from __future__ import annotations

from collections import Counter

import assembler
from assembler.scheduling_profile import PROFILE
from assembler.stall_solver import StallCapacityError

from .reuse import ReuseError, resolve, verify_marks


def _pad(source, instructions, ids, occupied, padding, deficits, error):
    """Repair disjoint capacity failures together, then verify the new stream."""
    counts = Counter()
    keys = []
    for inst in ids:
        keys.append((inst, counts[inst]))
        counts[inst] += 1
    lines = source.splitlines(keepends=True)
    updated = list(ids)
    # The witnesses are ordered by consumer. Work backwards so the line
    # numbers and PCs from this import remain valid for earlier insertions.
    for path, deficit, reason in reversed(error.local_deficits):
        first, last = path[0], path[-1]
        start, end = keys[first], keys[last]
        key = start, end, reason
        if (start[0] in padding or end[0] in padding or
                (key in deficits and deficits[key] <= deficit)):
            raise error
        deficits[key] = deficit
        count = (deficit + PROFILE.max_stall - 1) // PROFILE.max_stall
        names = []
        seq = 0
        while len(names) < count:
            label = f"padding.{end[0]}.{end[1]}.{seq}"
            seq += 1
            if label in occupied or label in padding:
                continue
            names.append(label)
            padding[label] = (f"NOP for {reason} from {start[0]} part {start[1]} "
                              f"to {end[0]} part {end[1]} ({deficit} extra cycles)")
        line = instructions[last].line - 1
        lines[line:line] = ["    NOP;\n"] * count
        updated[last:last] = names
    return "".join(lines), tuple(updated)


def schedule(source, ids, occupied, required, *, reuse, policy, profile, initial=None):
    """Make space only when the real solver reports an impossible interval.

    A pad goes immediately before the consumer, after any labels, so even
    a branch taken directly to the consumer executes the new instruction.
    Re-import after each batch to rebuild label addresses, CFG paths, scoreboards,
    reuse marks and their physical PC bindings.
    """
    padding = {}
    deficits = {}
    while True:
        resolved = resolve(required, ids)
        try:
            raw = initial
            initial = None
            if raw is None or resolved:
                raw = assembler.import_sass(source, required_reuse=resolved)
            if len(raw.instructions) != len(ids):
                raise ValueError("instruction count changed during SASS import")
            machine = raw.schedule(reuse=reuse, cfg_scoreboards=policy, latency_profile=profile)
            verify_marks(machine, resolved)
            machine.verify_schedule(latency_profile=profile)
            return source, ids, machine, padding
        except assembler.ReuseConstraintError as error:
            raise ReuseError.from_assembler(ids, error) from error
        except StallCapacityError as error:
            source, ids = _pad(source, raw.instructions, ids, occupied, padding, deficits, error)
