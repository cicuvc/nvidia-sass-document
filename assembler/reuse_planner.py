"""Conservative operand-reuse cache planning for sm120 Machine IR.

Match a producer to the next relevant fixed-collector read in its block.
A cached value may survive several instructions, including a scoreboard-
waited load into its register. Track writes independently of collector reads.
"""
from dataclasses import dataclass, replace

from .catalog_v2 import sm120_backend
from .machine_ir import (MachineFunction, MachineInst, Word,
                         _normalize_reuse_requirements)
from .sass_latencies import model_for
from .scheduling_profile import PROFILE


_SLOT_ORDER = ("Ra", "Rb", "Rc")


@dataclass(frozen=True)
class ReuseMark:
    producer: int
    consumer: int | None
    slot: str
    registers: tuple[Word, ...]


@dataclass(frozen=True)
class ReuseRejection:
    producer: int
    slot: str
    code: str
    detail: str
    consumer: int | None = None


class ReuseConstraintError(ValueError):
    def __init__(self, producer: int, slot: str, code: str, detail: str):
        self.producer = producer
        self.slot = slot
        self.code = code
        self.detail = detail
        super().__init__(
            f'required reuse i{producer}:{slot} rejected ({code}): {detail}')


@dataclass(frozen=True)
class ReusePlan:
    """A rewritten function plus decisions made by the planner."""
    function: MachineFunction
    added: tuple[ReuseMark, ...]
    preserved: tuple[ReuseMark, ...]
    required: tuple[ReuseMark, ...]
    rejected: tuple[ReuseRejection, ...]


def _optional_sites(original, candidate, plan):
    """Only newly marked instructions outside native and required intervals."""
    eligible = {m.producer for m in plan.added}
    for mark in (*plan.required, *plan.preserved):
        end = mark.consumer if mark.consumer is not None else mark.producer + 1
        eligible.difference_update(range(mark.producer, end))
    return {pc for pc in eligible if candidate.instructions[pc].planned_reuse
            and not original.instructions[pc].planned_reuse
            and not original.instructions[pc].reuse_mask
            and PROFILE.fixed_control(candidate.instructions[pc].mnemonic) is None}


def retry_without_expired_reuse(original, candidate, plan, controls):
    """Prune optional hints separated from the collector read by END_GROUP.

    An END_GROUP on the consumer still permits the read. Dropping the last
    bit may cause an earlier group end, so walk backward through producers.
    """
    if not any(m.consumer > m.producer + 1 for m in plan.added):
        return None
    eligible = _optional_sites(original, candidate, plan)
    uses = {}
    for m in plan.added:
        if m.producer in eligible and m.consumer > m.producer + 1:
            uses.setdefault(m.producer, []).append(m)
    if not uses:
        return None
    rewritten = {}
    end = len(controls)
    for pc in reversed(range(end)):
        if controls[pc].yield_val:
            end = pc
        if pc not in uses:
            continue
        inst = candidate.instructions[pc]
        mask = inst.planned_reuse
        for mark in uses[pc]:
            if end < mark.consumer:
                mask &= ~dict(inst.opex_reuse_slots)[mark.slot]
        if mask != inst.planned_reuse:
            if mask:
                rewritten[pc] = replace(inst, planned_reuse=mask, controls=dict(inst.controls, batch_t=mask))
            else:
                rewritten[pc] = original.instructions[pc]
                if PROFILE.yield_for(controls[pc].stall):
                    end = pc
    if not rewritten:
        return None
    return replace(candidate, instructions=tuple(rewritten.get(i.id, i) for i in candidate.instructions))


def retry_without_optional_reuse(original, candidate, plan, error):
    """Lift only optional stall ceilings sufficient to repair a local interval.

    Reuse limits the producer to trans11. Without it the same instruction
    can encode up to 15 cycles. Never consume the last PC's stall for an
    incoming dependency. Its control fields belong to the next interval.
    The caller re-solves and verifies the full function after any change.
    """
    eligible = _optional_sites(original, candidate, plan)
    entries = {block.id for block in candidate.blocks}
    gain = PROFILE.max_stall - PROFILE.max_wait
    remove = set()
    for path, deficit, _ in error.local_deficits:
        if any(pc != path[0] + i or pc in entries for i, pc in enumerate(path[1:], 1)):
            continue
        choices = [pc for pc in path[:-1] if pc in eligible]
        needed = (deficit + gain - 1) // gain
        if 0 < needed <= len(choices):
            remove.update(choices[-needed:])
    if not remove:
        return None
    instructions = list(candidate.instructions)
    for pc in remove:
        instructions[pc] = original.instructions[pc]
    return replace(candidate, instructions=tuple(instructions))


def _slot_reads(inst: MachineInst, slot: str) -> tuple[Word, ...]:
    return tuple(sorted(word for word, roles in inst.reads.items() if slot in roles))


def _boundary(inst: MachineInst):
    if inst.guard is not None:
        return "guarded", "predicated instruction"
    if "dynamic_register_range" in inst.missing:
        return "unknown-registers", "indexed register footprint is not bound"
    if (any(edge.kind != "next" for edge in inst.edges)
            or inst.mnemonic in PROFILE.execution_boundaries):
        return "control-flow", "execution or control-flow boundary"
    return None


def _match_read(inst, slot, regs, reads, writes, stop, end):
    """Check the whole source group against the first event affecting it."""
    pc = inst.id
    if not regs or any(file != "GPR" or reg == 255 for file, reg in regs):
        return ReuseRejection(pc, slot, "no-register-source",
                              "reuse requires a live GPR source")
    if any(word in inst.writes for word in regs):
        return ReuseRejection(pc, slot, "source-overwritten",
                              "producer writes the retained source")

    # Each bank may be replaced separately, but a reuse bit marks the
    # entire source. Never accept a partial match or skip a conflicting read.
    consumer, group = min(reads.get((slot, reg & 1), (end, ())) for _, reg in regs)
    write = min(writes.get(word, end) for word in regs)
    if write < consumer:
        return ReuseRejection(pc, slot, "intervening-write",
                              f"i{write} overwrites a retained source before its next collector read",
                              write)
    if consumer == end:
        return ReuseRejection(pc, slot, *stop)
    if group != regs:
        return ReuseRejection(pc, slot, "consumer-mismatch",
                              "next use of the slot and bank reads a different register group",
                              consumer)
    return ReuseMark(pc, consumer, slot, regs)


def _cache_shapes(function: MachineFunction, outside: set[int]):
    """Index the next collector read and next physical write in one reverse pass."""
    shapes = {}
    end = len(function.instructions)
    for block in function.blocks:
        reads = {}
        writes = {}
        stop = ("cross-block", "end of basic block", None)
        for pc in reversed(block.instructions):
            inst = function.instructions[pc]
            if pc in outside:
                continue
            inst.check_scheduling_binding()
            slots = inst.opex_reuse_slots
            boundary = _boundary(inst)
            if boundary:
                reads.clear()
                writes.clear()
                stop = (*boundary, pc)
                for slot, _ in slots:
                    shapes[pc, slot] = ReuseRejection(pc, slot, *stop)
                continue

            # Only COUPLED_MATH reads use the main collector in this model.
            # Opex bits select which sources can retain a value. A read can
            # still consume a value even if it cannot mark the slot again.
            main = inst.description["timing"]["instruction_type"] == "INST_TYPE_COUPLED_MATH"
            sources = {slot: _slot_reads(inst, slot) for slot in _SLOT_ORDER} if main else {}
            for slot, _ in slots:
                if main:
                    shapes[pc, slot] = _match_read(inst, slot, sources[slot], reads, writes, stop, end)
                else:
                    shapes[pc, slot] = ReuseRejection(
                        pc, slot, "independent-collector", "source bypasses the main collector")

            # Avoid opportunities across an observed group end. It can change
            # during scheduling, so never rely on it to make an overwrite safe.
            # The group-ending instruction itself may still consume a mark.
            if inst.controls.get("yield_val") == 1:
                reads.clear()
                writes.clear()
                stop = ("end-group", "intervening instruction ends the issue group", pc)
            for word in inst.writes:
                if word[0] == "GPR":
                    writes[word] = pc
            for slot, regs in sources.items():
                for file, reg in regs:
                    if file == "GPR" and reg != 255:
                        reads[slot, reg & 1] = (pc, regs)
    return shapes


def _gpr_inputs(inst):
    return {role for (file, _), roles in inst.data_reads.items() if file == "GPR"
            for role in roles if role in _SLOT_ORDER}


def bind_required_groups(function, ops):
    """Protect each required mark up to, but excluding, its collector read."""
    for mark in function.plan_reuse(add=False).required:
        producer, slot = mark.producer, mark.slot
        if slot not in function.instructions[producer].reuse_slots:
            raise ReuseConstraintError(producer, slot, 'missing-mark',
                                       'the required reuse bit is absent')
        for pc in range(producer, mark.consumer):
            op = ops[pc]
            fixed = PROFILE.fixed_control(op.name)
            if fixed and fixed[1]:
                raise ReuseConstraintError(producer, slot, 'fixed-yield',
                                           f'i{pc} {op.name} ends the issue group')
            if op.keep_group_for is None:
                op.keep_group_for = (producer, slot)


def _control_rejection(inst: MachineInst, slot: str, consumer: int, successor: MachineInst,
                       prefer_yield=False):
    fixed = PROFILE.fixed_control(inst.mnemonic)
    if fixed is not None and fixed[1] != 0:
        return ReuseRejection(
            inst.id, slot, "fixed-yield",
            "instruction has a fixed yield=1 control", consumer)
    if fixed is not None and not 1 <= fixed[0] <= 11:
        return ReuseRejection(
            inst.id, slot, "fixed-stall",
            "instruction has a fixed control outside trans1..trans11", consumer)
    stall = inst.controls.get("stall")
    if stall is not None and not 1 <= int(stall) <= 11:
        return ReuseRejection(
            inst.id, slot, "stall-range",
            "reuse requires one of the trans1..trans11 encodings", consumer)
    # A reuse bit caps the producer's stall at trans11. Even when its
    # retained input is read later, the next instruction can need a longer
    # RAW gap on a different result (e.g. LOP3.Pu -> P2R.PR_PRED).
    for word in inst.writes.keys() & successor.reads.keys():
        model = model_for(sm120_backend()[0].db)
        for src in inst.writes[word]:
            for dst in successor.reads[word]:
                gap = model.gap("TRUE", word[0], (inst.mnemonic, src, inst.conditions),
                                (successor.mnemonic, dst, successor.conditions))
                if gap is not None and gap > PROFILE.max_wait:
                    return ReuseRejection(inst.id, slot, "stall-range",
                                          f"i{successor.id} needs a {gap}-cycle RAW gap", consumer)
                # Keeping a two-source accumulator chain in one issue group
                # can lose throughput under contention. Use the base table
                # as a cost estimate only. Timing legality is solved later.
                if (prefer_yield and consumer == successor.id and word[0] == "GPR"
                        and gap and PROFILE.yield_for(gap)
                        and len(_gpr_inputs(inst)) <= 2 and len(_gpr_inputs(successor)) <= 2):
                    return ReuseRejection(inst.id, slot, "prefer-end-group",
                                          "dependent two-source arithmetic", consumer)
    return None


def plan_reuse(function: MachineFunction, *, required_reuse=None,
               add=True, prefer_yield=False) -> ReusePlan:
    """Add opex reuse for a matching collector read of the same live value.

    Existing nonzero reuse marks are treated as native semantic annotations:
    they are preserved, but not re-justified or removed.  Planning
    is conservative around guards and control flow until those cases have
    runtime evidence. ``add=False`` preserves native reuse and enforces
    requirements without selecting new optional slots. ``required_reuse`` and
    constraints stored on the imported function are hard: an unsafe or
    unencodable requirement raises :class:`ReuseConstraintError`.
    ``prefer_yield`` skips optional reuse across an adjacent GPR dependency
    that would normally end the issue group when both instructions have at
    most two GPR source slots. It never overrides an existing or required mark.
    """
    extra = _normalize_reuse_requirements(
        required_reuse, function.labels, len(function.instructions))
    constraints = frozenset(function.required_reuse) | extra
    required_by_producer = {}
    for producer, slot in constraints:
        if not 0 <= producer < len(function.instructions):
            raise ReuseConstraintError(
                producer, slot, "invalid-instruction",
                "required reuse instruction is out of range")
        if slot not in _SLOT_ORDER:
            raise ReuseConstraintError(
                producer, slot, "unsupported-slot",
                "required reuse only supports opex Ra/Rb/Rc")
        required_by_producer.setdefault(producer, set()).add(slot)

    added = []
    preserved = []
    required = []
    rejected = []
    rewritten = []
    from .sass_cfg import opaque_islands
    outside = opaque_islands(function)
    candidates = _cache_shapes(function, outside)

    for producer in function.instructions:
        if producer.id in outside:
            if required_by_producer.get(producer.id, set()) - set(producer.reuse_slots):
                raise ValueError(f'i{producer.id}: cannot change reuse outside the caller CFG')
            rewritten.append(producer)
            continue
        supported = producer.opex_reuse_slots
        required_here = required_by_producer.get(producer.id, set())
        missing = required_here - {slot for slot, _ in supported}
        if missing:
            slot = min(missing, key=_SLOT_ORDER.index)
            raise ReuseConstraintError(
                producer.id, slot, "unsupported-slot",
                "selected instruction form has no reuse for this operand")
        if not supported:
            rewritten.append(producer)
            continue

        old_mask = producer.reuse_mask
        new_mask = old_mask
        for slot, bit in supported:
            decision = candidates[producer.id, slot]
            if isinstance(decision, ReuseMark):
                failure = _control_rejection(producer, slot, decision.consumer,
                                             function.instructions[producer.id + 1],
                                             prefer_yield and not (old_mask or required_here))
            else:
                failure = decision
            if slot in required_here:
                if failure:
                    raise ReuseConstraintError(
                        producer.id, slot, failure.code, failure.detail)
                required.append(decision)
            if old_mask & bit:
                # Preserve imported hints even when the conservative scan
                # cannot associate them with a specific consumer.
                preserved.append(decision if isinstance(decision, ReuseMark) else
                                 ReuseMark(producer.id, None, slot, _slot_reads(producer, slot)))
            elif failure:
                rejected.append(failure)
            elif not add and slot not in required_here:
                rejected.append(ReuseRejection(
                    producer.id, slot, "disabled",
                    "optional reuse selection is disabled", decision.consumer))
            else:
                new_mask |= bit
                added.append(decision)

        if new_mask == producer.planned_reuse and new_mask == old_mask:
            rewritten.append(producer)
            continue

        controls = dict(producer.controls)
        controls["batch_t"] = new_mask
        controls["yield_val"] = 0
        rewritten.append(replace(producer, controls=controls, planned_reuse=new_mask))

    return ReusePlan(
        replace(function, instructions=tuple(rewritten),
                required_reuse=constraints),
        tuple(added), tuple(preserved), tuple(required), tuple(rejected))
