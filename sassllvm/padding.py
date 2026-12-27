"""Legalize physical issue distances that do not fit the control fields."""
from __future__ import annotations

import assembler
from assembler.scheduling_profile import PROFILE
from assembler.stall_solver import StallCapacityError

from .reuse import ReuseError, resolve, verify_marks


def _key(ids, pc):
    """Stable virtual instruction and part, unchanged by padding elsewhere."""
    return ids[pc], ids[:pc].count(ids[pc])


def schedule(source, ids, occupied, required, *, reuse, policy, profile):
    """Make space only when the real solver reports an impossible interval.

    A pad goes immediately before the consumer, after any labels, so even
    a branch taken directly to the consumer executes the new instruction.
    Re-import each time to rebuild label addresses, CFG paths, scoreboards,
    reuse marks and their physical PC bindings.
    """
    padding = {}
    deficits = {}
    while True:
        resolved = resolve(required, ids)
        try:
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
            first, last = error.path[0], error.path[-1]
            start, end = _key(ids, first), _key(ids, last)
            key = start, end, error.reason
            if (start[0] in padding or end[0] in padding or
                    (key in deficits and deficits[key] <= error.deficit)):
                raise
            deficits[key] = error.deficit
            count = (error.deficit + PROFILE.max_stall - 1) // PROFILE.max_stall
            names = []
            seq = 0
            while len(names) < count:
                label = f"padding.{end[0]}.{end[1]}.{seq}"
                seq += 1
                if label in occupied or label in padding:
                    continue
                names.append(label)
                padding[label] = (f"NOP for {error.reason} from {start[0]} part {start[1]} "
                                  f"to {end[0]} part {end[1]} ({error.deficit} extra cycles)")
            line = raw.instructions[last].line - 1
            lines = source.splitlines(keepends=True)
            lines[line:line] = ["    NOP;\n"] * count
            source = "".join(lines)
            ids = ids[:last] + tuple(names) + ids[last:]
