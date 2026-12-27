"""Map selected-instruction reuse constraints to the assembler's physical PCs."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

from assembler import ReuseConstraintError


Requirements = dict[tuple[str, int], tuple[str, ...]]


class ReuseError(ValueError):
    """A hard producer-slot requirement could not be satisfied."""

    def __init__(self, site, part, slot, code, detail, pc=None):
        self.producer, self.part, self.pc = site, part, pc
        self.slot, self.code, self.detail = slot, code, detail
        super().__init__(f"{site}[{part}] {slot} reuse rejected ({code}): {detail}")

    @classmethod
    def from_assembler(cls, ids, error):
        pc = error.producer
        site = ids[pc]
        part = ids[:pc].count(site)
        return cls(site, part, error.slot, error.code, error.detail, pc)


def normalize(required) -> Requirements:
    """Canonicalize slots, checking Python inputs before invoking allocation."""
    if required is None:
        return {}
    if not isinstance(required, Mapping):
        raise ValueError("required_reuse must map (instruction ID, part) to operand slots")
    result = {}
    for key, slots in required.items():
        if (not isinstance(key, tuple) or len(key) != 2 or not isinstance(key[0], str)
                or type(key[1]) is not int or key[1] < 0):
            raise ValueError("reuse needs a string instruction ID and a nonnegative integer part")
        if isinstance(slots, str):
            slots = (slots,)
        if (not isinstance(slots, (list, tuple)) or not slots
                or any(s not in ("Ra", "Rb", "Rc") for s in slots)):
            raise ValueError("reuse needs one or more slots from Ra, Rb, Rc")
        result[key] = tuple(sorted(set(slots)))
    return result


def records(required: Requirements):
    return [{"id": site, "part": part, "slots": list(slots)}
            for (site, part), slots in sorted(required.items())]


def resolve(required: Requirements, ids: tuple[str, ...]) -> dict[int, tuple[str, ...]]:
    """Resolve after spill insertion, removal of copies and template expansion."""
    if not required:
        return {}
    result = {}
    parts = Counter()
    for pc, site in enumerate(ids):
        key = site, parts[site]
        if key in required:
            result[pc] = required[key]
        parts[site] += 1
    if len(result) != len(required):
        key = next(k for k in sorted(required) if k[1] >= parts[k[0]])
        raise ReuseError(*key, required[key][0], "missing-part",
                         f"producer has {parts[key[0]]} physical instructions")
    return result


def verify_marks(machine, resolved):
    if not resolved:
        return
    for pc, slots in resolved.items():
        for slot in slots:
            if slot not in machine.instructions[pc].reuse_slots:
                raise ReuseConstraintError(pc, slot, "missing-mark", "required reuse was not encoded")
    # Once issue groups are fixed an intervening END_GROUP can invalidate
    # a candidate found on the original control-free stream.
    machine.plan_reuse(add=False)
