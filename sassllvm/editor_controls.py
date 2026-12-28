"""Additional delay floors and waits on a verified automatic schedule.

The scheduler owns every claim, mandatory wait, issue group and reuse hint.
Resolve stable sites on each candidate, add only the requested restrictions,
then verify and encode the retimed function before exposing the result.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import re

import assembler
from assembler.cfg_schedule import walk_after
from assembler.cfg_scoreboards import can_wait
from assembler.sass_encoder import EncodeError
from assembler.sass_schedule import machine_controls
from assembler.scheduling_profile import PROFILE

from .allocation_banks import evaluate_banks
from .allocation_writeback import evaluate_writeback
from .render import attach_controls


CONTROL_EDITS = ("min_stall", "release_stall", "wait_for", "release_wait")


@dataclass(frozen=True, order=True)
class Site:
    id: str
    part: int = 0

    def __str__(self):
        return f"{self.id}[{self.part}]"


@dataclass(frozen=True, order=True)
class Wait:
    target: Site
    producer: Site
    field: str


class ControlError(ValueError):
    def __init__(self, code, detail, site=None):
        self.code, self.detail, self.site = code, detail, site
        super().__init__(f"{site}: {detail}" if site else detail)


def physical_sites(ids, removed):
    """Keep the original part number when earlier MOVs were coalesced."""
    parts = Counter()
    for site in ids:
        while parts[site] in removed.get(site, ()):
            parts[site] += 1
        yield Site(site, parts[site])
        parts[site] += 1


def _site(name, part):
    if not isinstance(name, str) or not name or type(part) is not int or part < 0:
        raise ControlError("site", "controls need a string instruction ID and a nonnegative part")
    return Site(name, part)


@dataclass(frozen=True)
class ControlPlan:
    floors: tuple[tuple[Site, int], ...] = ()
    waits: tuple[Wait, ...] = ()

    def __bool__(self):
        return bool(self.floors or self.waits)

    def edit(self, request):
        op = request["op"]
        site = _site(request["id"], request.get("part", 0))
        if op in ("min_stall", "release_stall"):
            floors = dict(self.floors)
            if op == "min_stall":
                cycles = request["cycles"]
                if type(cycles) is not int or not 1 <= cycles <= PROFILE.max_stall:
                    raise ControlError("cycles", f"minimum stall must be in 1..{PROFILE.max_stall}", site)
                floors[site] = cycles
            elif floors.pop(site, None) is None:
                raise ControlError("missing", "no minimum stall to release", site)
            return replace(self, floors=tuple(sorted(floors.items())))

        producer = _site(request["producer"], request.get("producer_part", 0))
        field = request.get("field", "wr_sb")
        if field not in ("wr_sb", "rd_sb"):
            raise ControlError("field", "wait field must be wr_sb or rd_sb", site)
        wait = Wait(site, producer, field)
        waits = set(self.waits)
        if op == "wait_for":
            waits.add(wait)
        elif wait not in waits:
            raise ControlError("missing", f"no wait for {producer}.{field} to release", site)
        else:
            waits.remove(wait)
        return replace(self, waits=tuple(sorted(waits)))


# Protocol operations have obligations outside the ordinary completion
# and source-release counters, even if a particular encoding uses none.
_BOUNDARIES = frozenset({
    "BAR", "WARPSYNC", "MEMBAR", "FENCE", "LDGSTS", "LDGDEPBAR", "DEPBAR",
    "GRIDDEPBAR", "CCTL", "CCTLL", "ERRBAR", "NANOSLEEP", "CGAERRBAR", "ARRIVES",
    "ACQBULK", "SYNCS", "USETMAXREG", "UGETNEXTWORKID",
    "CALL", "RET", "PREEXIT", "RPCMOV", "BPT",
}) | PROFILE.execution_boundaries | PROFILE.commit_ops


def _protocol(op):
    return bool(op.name in _BOUNDARIES or op.name.startswith(("UTMA", "UCGABAR"))
                or op.name in PROFILE.protocols or op.manual
                or op.group_wait is not None or op.depbar_drains or op.external_fields
                or op.completion_users or op.effects.signal_completion or op.effects.requires)


def _reader_only(ops, cfg, controls, targets):
    """An extra wait for one result must respect LDC/U co-claims too."""
    blocked = {}
    if not targets:
        return blocked
    for pc in sorted(cfg.reachable):
        sb = controls[pc].wr_sb
        src = ops[pc]
        if sb == PROFILE.none or src.effects.result_wait != "first_access":
            continue

        def retired(i):
            return sb in ops[i].depbar_drains or (sb in controls[i].req_bits and not ops[i].guarded)

        for i, _, _ in walk_after(pc, cfg, controls, retired):
            if i in targets and src.writes.keys().isdisjoint(ops[i].reads):
                blocked[i, sb] = pc
    return blocked


def _apply(plan, sites, positions, ops, cfg, controls, model):
    records = []
    blocks = {pc: b.start for b in cfg.blocks for pc in b}
    reserved = set()
    for op, c in zip(ops, controls, strict=True):
        if _protocol(op):
            reserved.update((c.wr_sb, c.rd_sb, op.group_wait))
            reserved.update(op.depbar_drains)

    def ordinary(pc):
        op = ops[pc]
        site = sites[pc]
        if pc not in cfg.reachable:
            raise ControlError("unreachable", "site is outside the reachable CFG", site)
        if PROFILE.fixed_control(op.name) is not None or controls[pc].stall == 0:
            raise ControlError("fixed", "cannot retime fixed or draining controls", site)
        if op.guarded or op.effects.wait_group is not None:
            raise ControlError("conditional", "cannot retime guarded or control-transfer instructions", site)
        if _protocol(op):
            raise ControlError("protocol", f"cannot cross a {op.name} protocol boundary", site)

    def raise_stall(pc, cycles):
        c = controls[pc]
        maximum = PROFILE.max_stall if c.yield_val else PROFILE.max_wait
        if cycles > maximum:
            raise ControlError("end-group", f"stall {cycles} would change the issue group, maximum is {maximum}",
                               sites[pc])
        c.stall = max(c.stall, cycles)

    for site, cycles in plan.floors:
        pc = positions[site]
        ordinary(pc)
        raise_stall(pc, cycles)
        records.append(dict(op="min_stall", id=site.id, part=site.part, pc=pc, cycles=cycles))

    # Resolve earlier waits first. A later request cannot claim to drain a
    # producer that was already retired at an intervening requested wait.
    blocked = _reader_only(ops, cfg, controls, {positions[w.target] for w in plan.waits})
    for wait in sorted(plan.waits, key=lambda w: positions[w.target]):
        site, producer = wait.target, wait.producer
        start, end = positions[producer], positions[site]
        if start >= end or blocks.get(start) != blocks.get(end):
            raise ControlError("order", f"{producer} must precede this wait in the same physical block", site)
        for pc in range(start, end + 1):
            ordinary(pc)
        if not can_wait(ops[end], model):
            raise ControlError("carrier", "instruction cannot carry an ordinary wait", site)
        sb = getattr(controls[start], wait.field)
        if sb == PROFILE.none:
            raise ControlError("no-claim", f"producer has no {wait.field} claim", producer)
        if sb in reserved:
            raise ControlError("protocol", f"SB{sb} participates in a protocol", producer)
        latest = start
        for pc in range(start + 1, end):
            c = controls[pc]
            if sb in c.req_bits:
                raise ControlError("retired", f"{sites[pc]} already waits on SB{sb} from {producer}", site)
            if sb in (c.wr_sb, c.rd_sb):
                latest = pc
        if (end, sb) in blocked and sb not in controls[end].req_bits:
            owner = sites[blocked[end, sb]]
            raise ControlError("first-access", f"{owner} requires a wait on a result reader", site)
        event = dict(op="wait_for", id=site.id, part=site.part, pc=end, producer=producer.id,
                     producer_part=producer.part, producer_pc=start, field=wait.field,
                     sb=sb, added=sb not in controls[end].req_bits)
        # Every outstanding co-claim must be waitable, including a younger
        # producer than the one named by the caller.
        distance = sum(c.stall for c in controls[latest:end])
        if distance < PROFILE.req_gap:
            raise_stall(latest, controls[latest].stall + PROFILE.req_gap - distance)
            event["gap_fix"] = dict(id=sites[latest].id, part=sites[latest].part,
                                    pc=latest, stall=controls[latest].stall)
        controls[end].req_bits.add(sb)
        records.append(event)
    for record in records:
        record["stall"] = controls[record["pc"]].stall
    return records


def _mask(field):
    offset, width = PROFILE.layout[field]
    return ((1 << width) - 1) << offset


def _verify_bits(old, new, records):
    """Reject changes to anything except authorized stall and req fields."""
    floors, waits = {}, {}
    for record in records:
        pc = record["pc"]
        if record["op"] == "min_stall":
            floors[pc] = record["stall"]
        else:
            waits.setdefault(pc, set()).add(record["sb"])
            if "gap_fix" in record:
                gap = record["gap_fix"]
                floors[gap["pc"]] = gap["stall"]
    for pc, ((lo, hi), (new_lo, new_hi)) in enumerate(zip(old, new, strict=True)):
        before = hi << 64 | lo
        after = new_hi << 64 | new_lo
        expected = before
        if pc in floors:
            stall = floors[pc]
            if stall < PROFILE.field(before, "stall"):
                raise ControlError("encoding", f"stall decreased at PC {pc}")
            expected = (expected & ~_mask("stall")) | (stall << PROFILE.layout["stall"][0])
        for sb in waits.get(pc, ()):
            expected |= 1 << (PROFILE.layout["req_bits"][0] + sb)
        if after != expected:
            raise ControlError("encoding", f"unexpected instruction or control bits changed at PC {pc}")


def retime(compiled, plan, selected):
    """Rebuild a candidate. Never mutate the automatically scheduled image."""
    if not plan:
        return compiled, []
    machine = compiled.machine
    a = compiled.allocation
    sites = list(physical_sites(compiled.ids, a.coalesced_words))
    positions = {site: pc for pc, site in enumerate(sites)}
    selected_blocks = {i.id: b.id for b in selected.blocks for i in b.instructions}
    for site in [s for s, _ in plan.floors] + [s for w in plan.waits for s in (w.target, w.producer)]:
        if site.id not in selected_blocks or site not in positions:
            raise ControlError("missing-site", "selected template part is not emitted", site)
    for wait in plan.waits:
        if selected_blocks[wait.producer.id] != selected_blocks[wait.target.id]:
            raise ControlError("order", "wait and producer must be in the same selected block", wait.target)
    records = []

    def adjust(ops, cfg, controls, model):
        records.extend(_apply(plan, sites, positions, ops, cfg, controls, model))
        return controls

    try:
        controls = machine_controls(machine, synthesize=False, indirect_policy="require",
                                    latency_profile=compiled.latency_profile, retime=adjust)
        updated = machine._with_controls(controls)
        updated.verify_schedule(latency_profile=compiled.latency_profile)
        reuse = updated.plan_reuse(add=False)
        plain, count = re.subn(r";\[[^\]\n]+\]$", ";", compiled.sass, flags=re.MULTILINE)
        if count != len(sites):
            raise ControlError("encoding", "control bracket count differs from the physical stream")
        sass = attach_controls(plain, updated)
        image = assembler.assemble_kernel(sass, arch="sm120", strict_deps=True)
        if image.encoded != updated.encode():
            raise ControlError("encoding", "retimed machine IR and SASS encode differently")
        _verify_bits(machine.encode(), image.encoded, records)
        if a.banks is not None:
            a = replace(a, banks=evaluate_banks(updated, reuse_plan=reuse))
        if a.writeback is not None:
            a = replace(a, writeback=evaluate_writeback(updated, banks=a.banks))
    except ControlError:
        raise
    except (SyntaxError, ValueError, assembler.MatchError, EncodeError) as error:
        raise ControlError("verification", str(error)) from error
    return replace(compiled, allocation=a, machine=updated, sass=sass, cubin=image.code), records
