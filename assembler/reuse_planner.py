"""Conservative operand-reuse cache planning for sm120 Machine IR.

The producer marks a source slot; the immediately following instruction may
consume that cached value by reading the same physical register in the same
slot.  A cache miss falls back to the register file, but a matching entry takes
priority over the freshly produced register value.  The planner therefore
never marks a source that the producer itself writes.
"""
from dataclasses import dataclass, replace

from .machine_ir import (MachineFunction, MachineInst, Word,
                         _normalize_reuse_requirements)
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


def _slot_reads(inst: MachineInst, slot: str) -> tuple[Word, ...]:
    return tuple(sorted(word for word, roles in inst.reads.items() if slot in roles))


def _block_ids(function: MachineFunction) -> dict[int, int]:
    return {pc: block.id for block in function.blocks for pc in block.instructions}


def _cache_shape(function: MachineFunction, producer: MachineInst, slot: str,
                 blocks: dict[int, int]):
    """Return (consumer, registers, rejection) for one producer source slot."""
    consumer_id = producer.id + 1
    if consumer_id >= len(function.instructions):
        return None, (), ReuseRejection(
            producer.id, slot, "not-adjacent",
            "producer has no next instruction")
    consumer = function.instructions[consumer_id]
    if blocks.get(producer.id) is None or blocks.get(producer.id) != blocks.get(consumer.id):
        return consumer, (), ReuseRejection(
            producer.id, slot, "cross-block",
            "producer and consumer are not in one basic block", consumer.id)
    if any(edge.kind != "next" for edge in producer.edges):
        return consumer, (), ReuseRejection(
            producer.id, slot, "control-flow",
            "producer is not a sequential instruction", consumer.id)
    if producer.guard is not None or consumer.guard is not None:
        return consumer, (), ReuseRejection(
            producer.id, slot, "guarded",
            "predicated reuse adjacency is not proven safe", consumer.id)
    if ("dynamic_register_range" in producer.missing
            or "dynamic_register_range" in consumer.missing):
        return consumer, (), ReuseRejection(
            producer.id, slot, "unknown-registers",
            "indexed register footprint is not bound", consumer.id)

    registers = _slot_reads(producer, slot)
    if not registers:
        return consumer, (), ReuseRejection(
            producer.id, slot, "no-register-source",
            "reuse slot is not a live GPR source", consumer.id)
    if any(file != "GPR" or register == 255 for file, register in registers):
        return consumer, (), ReuseRejection(
            producer.id, slot, "no-register-source",
            "reuse slot is not a live GPR source", consumer.id)
    if set(registers) & set(producer.writes):
        return consumer, registers, ReuseRejection(
            producer.id, slot, "source-overwritten",
            "producer writes the source value retained by reuse", consumer.id)
    if _slot_reads(consumer, slot) != registers:
        return consumer, registers, ReuseRejection(
            producer.id, slot, "consumer-mismatch",
            "next instruction does not read the same register group in the same slot",
            consumer.id)
    return consumer, registers, None


def _control_rejection(inst: MachineInst, slot: str, consumer: int | None):
    fixed = PROFILE.fixed_control(inst.mnemonic)
    if fixed is not None and fixed[1] != 0:
        return ReuseRejection(
            inst.id, slot, "fixed-yield",
            "instruction has a fixed yield=1 control", consumer)
    if fixed is not None and not 1 <= fixed[0] <= 11:
        return ReuseRejection(
            inst.id, slot, "fixed-stall",
            "instruction has a fixed control outside trans1..trans11", consumer)
    if inst.pins.get("yield_val") == 1:
        return ReuseRejection(
            inst.id, slot, "pinned-yield",
            "yield=1 is pinned and incompatible with reuse", consumer)
    stall = inst.controls.get("stall", inst.pins.get("stall"))
    if stall is not None and not 1 <= int(stall) <= 11:
        return ReuseRejection(
            inst.id, slot, "stall-range",
            "reuse requires one of the trans1..trans11 encodings", consumer)
    return None


def plan_reuse(function: MachineFunction, *, required_reuse=None,
               add=True) -> ReusePlan:
    """Add opex reuse only where the one-instruction cache contract is proved.

    Existing nonzero reuse marks are treated as native semantic annotations:
    they are preserved and pinned, but not re-justified or removed.  Planning
    is conservative around guards and control flow until those cases have
    runtime evidence. ``add=False`` preserves native reuse and enforces
    requirements without selecting new optional slots. ``required_reuse`` and
    constraints stored on the imported function are hard: an unsafe or
    unencodable requirement raises :class:`ReuseConstraintError`.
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
    blocks = _block_ids(function)

    for producer in function.instructions:
        supported = producer.opex_reuse_slots
        if not supported:
            if producer.id in required_by_producer:
                slot = min(required_by_producer[producer.id],
                           key=_SLOT_ORDER.index)
                raise ReuseConstraintError(
                    producer.id, slot, "unsupported-slot",
                    "selected instruction form has no opex A/B/C reuse")
            rewritten.append(producer)
            continue
        old_mask = producer.reuse_mask
        new_mask = old_mask
        safe = []
        required_here = required_by_producer.get(producer.id, set())
        supported_slots = {slot for slot, _bit in supported}
        missing = required_here - supported_slots
        if missing:
            slot = min(missing, key=_SLOT_ORDER.index)
            raise ReuseConstraintError(
                producer.id, slot, "unsupported-slot",
                "selected instruction form has no reuse for this operand")
        shapes = {}

        for slot, bit in supported:
            consumer, registers, rejection = _cache_shape(
                function, producer, slot, blocks)
            shapes[slot] = (consumer, registers, rejection)
            if slot in required_here and rejection is not None:
                raise ReuseConstraintError(
                    producer.id, slot, rejection.code, rejection.detail)
            if old_mask & bit:
                preserved.append(ReuseMark(
                    producer.id, consumer.id if consumer is not None else None,
                    slot, registers))
                continue
            if rejection is not None:
                rejected.append(rejection)
                continue
            safe.append((slot, bit, consumer, registers))

        if safe and not add:
            for slot, _bit, consumer, _registers in safe:
                if slot not in required_here:
                    rejected.append(ReuseRejection(
                        producer.id, slot, "disabled",
                        "optional reuse selection is disabled", consumer.id))
            safe = [candidate for candidate in safe
                    if candidate[0] in required_here]

        control_rejection = None
        if safe or required_here:
            probe_slot = min(required_here or {safe[0][0]},
                             key=_SLOT_ORDER.index)
            probe_consumer = shapes[probe_slot][0]
            control_rejection = _control_rejection(
                producer, probe_slot,
                probe_consumer.id if probe_consumer is not None else None)
        if control_rejection is not None:
            if required_here:
                slot = min(required_here, key=_SLOT_ORDER.index)
                raise ReuseConstraintError(
                    producer.id, slot, control_rejection.code,
                    control_rejection.detail)
            for slot, _bit, consumer, _registers in safe:
                rejected.append(replace(
                    control_rejection, slot=slot, consumer=consumer.id))
            safe = []

        for slot in sorted(required_here, key=_SLOT_ORDER.index):
            consumer, registers, _rejection = shapes[slot]
            required.append(ReuseMark(
                producer.id, consumer.id if consumer is not None else None,
                slot, registers))

        for slot, bit, consumer, registers in safe:
            new_mask |= bit
            added.append(ReuseMark(producer.id, consumer.id, slot, registers))

        already_pinned = (producer.pins.get("batch_t") == new_mask
                          and producer.pins.get("yield_val") == 0)
        if new_mask == old_mask and (not new_mask or already_pinned):
            rewritten.append(producer)
            continue

        controls = dict(producer.controls)
        controls["batch_t"] = new_mask
        controls["yield_val"] = 0
        pins = dict(producer.pins)
        pins["batch_t"] = new_mask
        pins["yield_val"] = 0
        rewritten.append(replace(producer, controls=controls, pins=pins))

    return ReusePlan(
        replace(function, instructions=tuple(rewritten),
                required_reuse=constraints),
        tuple(added), tuple(preserved), tuple(required), tuple(rejected))
