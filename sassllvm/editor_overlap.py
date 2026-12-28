"""Compare the same contiguous read-bank window after candidate edits."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re

from .allocation_overlap import evaluate_read_overlap
from .editor_controls import Site, physical_sites
from .editor_edits import EditError


ASSUMPTIONS = (
    "One sm_120 warp with all inputs ready, in one basic block.",
    "Independent unguarded FFMA, FADD or FMUL, distinct scalar GPR inputs per issue.",
    "Stall 1, no scoreboard claims or waits, no operand reuse in or into the window.",
    "Destinations separate from all inputs, each destination repeated at most once per 16 issues.",
    "Only reads in this window are estimated. Measure runtime separately.",
)
_METRICS = ("even", "odd", "floor", "serial_cycles", "cycles", "cycles_per_op")


class OverlapError(ValueError):
    def __init__(self, code, detail, *, site=None, pc=None):
        self.fields = dict(kind="read_overlap", code=code, detail=detail, assumptions=ASSUMPTIONS)
        if site is not None:
            self.fields.update(id=site.id, part=site.part)
        if pc is not None:
            self.fields["pc"] = pc
        super().__init__(detail)


def _resolve(value, name, sites):
    if isinstance(value, str):
        site = Site(value)
    elif (isinstance(value, dict) and value.keys() == {"id", "part"} and isinstance(value["id"], str)
          and type(value["part"]) is int and value["part"] >= 0):
        site = Site(value["id"], value["part"])
    else:
        raise EditError(f"{name} needs an instruction ID or an object with id and a nonnegative part")
    try:
        return sites.index(site)
    except ValueError:
        raise OverlapError("missing-site", f"{site} is not emitted", site=site) from None


def _sites(compiled):
    return list(physical_sites(compiled.ids, compiled.allocation.coalesced_words))


def _measure(compiled, sites, first, stop, compact):
    try:
        report = evaluate_read_overlap(compiled.machine, start=first, stop=stop)
    except ValueError as exc:
        match = re.match(r"i(\d+)\b", str(exc))
        pc = int(match[1]) if match else None
        site = sites[pc] if pc is not None else None
        raise OverlapError("unsupported", str(exc), site=site, pc=pc) from exc
    result = {k: getattr(report, k) for k in _METRICS}
    result.update(first_pc=first, last_pc=stop - 1, count=stop - first)
    if not compact:
        result["rows"] = [dict(id=sites[r.pc].id, part=sites[r.pc].part, pc=r.pc,
                               opcode=compiled.machine.instructions[r.pc].opcode,
                               slots=r.slots, cycles=r.cycles) for r in report.instructions]
    return result


@dataclass(frozen=True)
class Window:
    members: tuple[Site, ...]
    counts: dict[str, int]
    compact: bool
    baseline: dict

    @classmethod
    def resolve(cls, compiled, request):
        compact = request.get("compact", False)
        if type(compact) is not bool:
            raise EditError("compact must be a boolean")
        sites = _sites(compiled)
        first = _resolve(request["first"], "first", sites)
        last = _resolve(request["last"], "last", sites)
        if last < first:
            raise OverlapError("order", "last must be at or after first", site=sites[last], pc=last)
        report = _measure(compiled, sites, first, last + 1, compact)
        members = tuple(sites[first:last + 1])
        emitted = Counter(compiled.ids)
        return cls(members, {m.id: emitted[m.id] for m in members}, compact, report)

    def compare(self, compiled):
        sites = _sites(compiled)
        pc = {site: n for n, site in enumerate(sites)}
        emitted = Counter(compiled.ids)
        for site in self.members:
            if site not in pc:
                raise OverlapError("missing-site", f"candidate lost {site}", site=site)
            if emitted[site.id] != self.counts[site.id]:
                raise OverlapError("changed-scope", f"{site.id} changed its emitted instruction count",
                                   site=site, pc=pc[site])
        # Follow reordered operations by identity. A new copy or spill in
        # the middle invalidates the comparison even if both ends survive.
        first = min(pc[m] for m in self.members)
        stop = max(pc[m] for m in self.members) + 1
        if stop - first != len(self.members):
            members = set(self.members)
            other = next(site for site in sites[first:stop] if site not in members)
            raise OverlapError("changed-scope", f"{other} entered the window", site=other, pc=pc[other])
        trial = _measure(compiled, sites, first, stop, self.compact)
        return trial, {k: trial[k] - self.baseline[k] for k in _METRICS}
