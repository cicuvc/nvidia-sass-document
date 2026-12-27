"""Import sm120 SASS into an ordered, physical-register Machine IR."""
from copy import deepcopy
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import partial

from .catalog_v2 import attach_inputs, bound_flow, sm120_backend
from .native_protocol import NativeCompletion, lift_native_protocol
from .operand import ParamDecl, Sched
from .raw_gap_rules import register_operands
from .sass_cfg import conditional_transfer, target_indices
from .sass_effects import physical_effects, uses_execution_predicate
from .sass_latencies import model_for
from .sass_matcher import MatchResult
from .sass_program import BoundProgram
from .scoreboard_streams import (ScoreboardStream, check_streams,
                                 native_copy_streams, verify_bindings)


Word = tuple[str, int]
# The v2 matcher also supplies defaults for the encoding control fields.
# A hole in an imported schedule must stay unknown in the public bindings.
_CONTROL_SLOTS = {"dst_wr_sb", "src_rel_sb", "req_bit_set", "usched_info", "batch_t"}
_GUARD_SLOTS = ("Pg", "Pg_not", "UPg", "UPg_not")
# sm120's three-bit opex reuse field. Scaled MMA's independent reuse_src_h
# stays in the operand bindings across scheduling and reuse planning.
OPEX_REUSE_SLOTS = (
    ("reuse_src_a", "Ra", 1),
    ("reuse_src_b", "Rb", 2),
    ("reuse_src_c", "Rc", 4),
)
_OPEX_REUSE_FIELDS = frozenset(name for name, _, _ in OPEX_REUSE_SLOTS)
_REUSE_SLOT_ALIASES = {
    "a": "Ra", "ra": "Ra", "reuse_src_a": "Ra",
    "b": "Rb", "rb": "Rb", "reuse_src_b": "Rb",
    "c": "Rc", "rc": "Rc", "reuse_src_c": "Rc",
}


@dataclass(frozen=True)
class Edge:
    kind: str
    target: int | None = None  # instruction ID; None for external/unresolved/exit


@dataclass(frozen=True)
class RelativeTarget:
    instruction: int
    label: str | None = None


@dataclass(frozen=True)
class ExecutionPredicate:
    """Physical binding of the named exec use, including its use-site inversion."""
    connector: str            # Pg or UPg, determined by the selected variant
    index: int
    negated: bool
    consulted: bool           # some group-control forms ignore the encoded predicate

    @property
    def file(self):
        return "PRED" if self.connector == "Pg" else "UPRED"

    @property
    def literal(self) -> bool | None:
        return not self.negated if self.index == 7 else None

    @property
    def read_word(self) -> Word | None:
        if self.consulted and self.index != 7:
            return self.file, self.index
        return None


@dataclass
class MachineInst:
    id: int
    line: int
    variant: dict = field(repr=False)
    opcode: str               # imported mnemonic and its modifiers
    slots: dict               # relative addresses are symbolic RelativeTarget operands
    exec: ExecutionPredicate
    data_reads: dict[Word, set]  # explicit and implicit reads other than exec
    writes: dict[Word, set]
    partial: set[Word]
    controls: dict            # observed or generated controls, empty for an unscheduled instruction
    inputs: dict
    edges: tuple[Edge, ...]
    missing: tuple[str, ...]  # inputs still needed for register/CFG analysis
    operand_kinds: tuple[str, ...]
    register_operands: dict   # direct register slots, widths and source modifiers
    conditions: frozenset     # active latency-table conditions for the bound form

    # Effects, rule selectors and CFG edges belong to one operand binding.
    # dataclasses.replace keeps this snapshot when changing control attributes.
    _analyzed_binding: tuple | None = field(default=None, repr=False, compare=False)

    planned_reuse: int = 0    # operand-cache mask selected by the reuse planner

    def _binding(self):
        return self.form, self.opcode, self.exec, self.slots, self.inputs

    def __post_init__(self):
        if self._analyzed_binding is None:
            self._analyzed_binding = deepcopy(self._binding())

    def check_scheduling_binding(self):
        if self._analyzed_binding != self._binding():
            raise ValueError(f'i{self.id}: operand binding changed; rebuild Machine IR effects and CFG before scheduling')

    @property
    def reads(self):
        word = self.exec.read_word
        if word is None:
            return self.data_reads
        return {**self.data_reads, word: self.data_reads.get(word, set()) | {self.exec.connector}}

    def complete_controls(self):
        missing = Sched.__dataclass_fields__.keys() - self.controls.keys()
        if missing:
            raise ValueError(f'i{self.id}: missing controls {sorted(missing)}')
        return Sched(**self.controls)

    @property
    def guard(self):
        """Compatibility view of an explicitly predicated instruction."""
        if self.exec.literal is True:
            return None
        return self.exec.file, self.exec.index, self.exec.negated

    @property
    def form(self):
        return self.variant["class"]

    @property
    def mnemonic(self):
        return self.variant["mnemonic"]

    @property
    def description(self):
        """Shared v2 form, including memory, protocol events and their guards."""
        return self.variant["record"]

    @property
    def opex_reuse_slots(self):
        """Reuse-capable operand slots packed into opex bits [124:122]."""
        available = self.description["slots"]
        return tuple((slot, bit) for descriptor, slot, bit in OPEX_REUSE_SLOTS
                     if descriptor in available)

    @property
    def reuse_mask(self):
        """The overloaded batch/reuse field; nonzero means reuse on this form."""
        if not self.opex_reuse_slots:
            return 0
        return int(self.controls.get("batch_t", 0))

    @property
    def reuse_slots(self):
        mask = self.reuse_mask
        return tuple(slot for slot, bit in self.opex_reuse_slots if mask & bit)


@dataclass
class MachineBlock:
    id: int
    instructions: tuple[int, ...]
    edges: tuple[Edge, ...]


@dataclass
class MachineFunction:
    name: str
    params: tuple[ParamDecl, ...]
    attributes: dict
    labels: dict[str, int]
    coop_groups: dict[int, int]
    instructions: tuple[MachineInst, ...]
    blocks: tuple[MachineBlock, ...]
    target: str = "sm120"
    # Hard opex reuse requirements as (instruction ID, Ra/Rb/Rc).
    required_reuse: frozenset[tuple[int, str]] = frozenset()

    scoreboard_streams: tuple[ScoreboardStream, ...] = ()

    # A protocol consumer maps to (producer ID, completion field) pairs.
    # An empty tuple declares a site with no incoming protocol waits.
    completion_waits: dict[int, tuple[tuple[int, str], ...]] = field(default_factory=dict)

    native_completions: tuple[NativeCompletion, ...] = ()  # evidence from the observed image
    cfg_scoreboards: str = "conservative"

    def check_completion_waits(self):
        size = len(self.instructions)
        for pc, sources in self.completion_waits.items():
            if type(pc) is not int or not 0 <= pc < size:
                raise ValueError(f'invalid completion consumer {pc!r}')
            for origin, claim in sources:
                if type(origin) is not int or not 0 <= origin < size or claim not in ('wr_sb', 'rd_sb'):
                    raise ValueError(f'i{pc}: invalid completion source {(origin, claim)!r}')

    def _matches(self):
        """Rebuild encoder bindings for the final layout without invoking the matcher."""
        layout = {inst.id: pc for pc, inst in enumerate(self.instructions)}
        layout[len(self.instructions)] = len(self.instructions)  # trailing label
        for pc, inst in enumerate(self.instructions):
            slots = dict(inst.slots)
            # Some UPg forms also have a fixed Pg encoding input.
            defaults = inst.description["syntax"]["binding_defaults"]
            slots.update((name, defaults[name]) for name in _GUARD_SLOTS if name in defaults)
            slots[inst.exec.connector] = inst.exec.index
            slots[inst.exec.connector + "_not"] = int(inst.exec.negated)
            # The shared encoder selects its reuse codec by the form's slots.
            for name in _OPEX_REUSE_FIELDS.intersection(inst.description["slots"]):
                slots[name] = 0
            for slot, value in inst.slots.items():
                if isinstance(value, RelativeTarget):
                    slots[slot] = 16 * (layout[value.instruction] - pc - 1)
            yield MatchResult(inst.variant, slots, inputs=inst.inputs)

    def encode(self):
        """Re-emit the instruction stream. Every control field must be known."""
        verify_bindings(self)
        _, encoder = sm120_backend()
        return [encoder.encode(match, inst.complete_controls())
                for inst, match in zip(self.instructions, self._matches(), strict=True)]

    def schedule(self, *, latency_profile=None, indirect_policy="require", reuse=False,
                 scoreboard_seed=None, scoreboard_count=6, scoreboard_pool=None,
                 cfg_scoreboards="conservative"):
        """Allocate controls from dependencies and planned reuse.

        An integer scoreboard_seed samples ordinary claims and req placement.
        scoreboard_pool restricts the eligible physical IDs. scoreboard_count
        caps the pool after reserving protocol counters.
        "bounded" assumes one converged group and empty counters on entry.
        "grouped" uses that contract to pack overlapping ordinary claims
        by deadline. It also recognizes unguarded BRA.U UPq as uniform
        and favors acyclic entry stalls over repeated loop-header stalls.
        reuse="balanced" preserves END_GROUP on dependent two-source
        arithmetic when no required or observed reuse masks are present.
        It also retries a local stall overflow without optional reuse if
        that can avoid adding a padding instruction. Optional hints cut
        off by an intervening END_GROUP are removed before the final solve.
        The returned snapshot keeps the policy for verification and retiming.
        """
        from .sass_schedule import allocate_controls
        from .schedule_randomization import ScoreboardSampling
        from .stall_solver import StallCapacityError
        sampling = ScoreboardSampling(scoreboard_seed, scoreboard_count,
                                      None if scoreboard_pool is None else tuple(scoreboard_pool))
        if isinstance(reuse, str) and reuse != "balanced":
            raise ValueError(f"unknown reuse policy: {reuse!r}")
        source = self
        plan = None
        if reuse or self.required_reuse:
            plan = self.plan_reuse(add=bool(reuse), prefer_yield=reuse == "balanced")
            source = plan.function
        if source.cfg_scoreboards != cfg_scoreboards:
            source = replace(source, cfg_scoreboards=cfg_scoreboards)
        while True:
            try:
                bound, controls = allocate_controls(source, latency_profile=latency_profile,
                                                    indirect_policy=indirect_policy, sampling=sampling)
            except StallCapacityError as error:
                if reuse != "balanced" or plan is None:
                    raise
                from .reuse_planner import retry_without_optional_reuse
                retry = retry_without_optional_reuse(self, source, plan, error)
                if retry is None:
                    raise
                source = retry
                continue
            if reuse == "balanced" and plan is not None:
                from .reuse_planner import retry_without_expired_reuse
                retry = retry_without_expired_reuse(self, source, plan, controls)
                if retry is not None:
                    source = retry
                    continue
            return bound._with_controls(controls)

    def _with_controls(self, controls):
        instructions = tuple(replace(inst, controls=dict(vars(c), req_bits=frozenset(c.req_bits)))
                             for inst, c in zip(self.instructions, controls, strict=True))
        result = replace(self, instructions=instructions)
        verify_bindings(result)
        return result

    def randomize_schedule(self, *, seed: int, stalls=True, end_groups=True,
                           latency_profile=None, indirect_policy="require"):
        """Resample a verified schedule's timing without changing block totals or SB bindings."""
        from .schedule_randomization import randomize_timing
        from .sass_schedule import machine_controls

        if type(seed) is not int:
            raise TypeError("schedule seed must be an integer")
        verify_bindings(self)
        retime = partial(randomize_timing, seed=seed, stalls=stalls, end_groups=end_groups,
                         entries={block.id for block in self.blocks})
        controls = machine_controls(self, synthesize=False, latency_profile=latency_profile,
                                    indirect_policy=indirect_policy, retime=retime)
        return self._with_controls(controls)

    def plan_reuse(self, *, required_reuse=None, add=True, prefer_yield=False):
        """Return a reuse plan with safe opex operand reuse annotations."""
        from .reuse_planner import plan_reuse
        return plan_reuse(self, required_reuse=required_reuse, add=add, prefer_yield=prefer_yield)

    def verify_schedule(self, *, latency_profile=None, indirect_policy="require", cfg_scoreboards=None):
        """Check the current controls against encoding, timing and scoreboard constraints."""
        from .sass_schedule import machine_controls
        verify_bindings(self)
        source = self if cfg_scoreboards is None else replace(self, cfg_scoreboards=cfg_scoreboards)
        machine_controls(source, synthesize=False, latency_profile=latency_profile,
                         indirect_policy=indirect_policy)

    def to_mir(self, *, ssa=True) -> str:
        """Render the current IR as linear text with instruction control attributes."""
        from .machine_ir_text import format_mir
        return format_mir(self, ssa=ssa)

    def register_ssa(self):
        from .machine_ssa import build_register_ssa
        return build_register_ssa(self)


def _flow(pc, size, inst, match, targets, relatives, db, relocated):
    record = match.variant["record"]
    flow = bound_flow(record, match.slot_map, inst.modifiers, db['profile'], db)
    transfer = next((e for e in flow if e["kind"] != "next"), None)
    following = (Edge("next", pc + 1),) if pc + 1 < size and any(e["kind"] == "next" for e in flow) else ()
    if transfer is None:
        return following, ()
    kind = transfer["kind"]
    dest = transfer.get("target", {})
    if kind == "call":
        skipped = following if conditional_transfer(inst) else ()
        following = (*[Edge("continuation", e.target) for e in following], *skipped)
        if relocated:
            resolved = targets.pop(pc, ())
            if resolved:
                return (*[Edge("call", target) for target in resolved], *following), ()
            return (Edge("call"), *following), ("external target",)
    if dest.get("kind") == "relative":
        slot = dest["bytes"]["slot"]
        off = match.slot_map[slot]
        target = pc + 1 + off // 16
        if off % 16:
            raise ValueError(f'i{pc}: unaligned relative target {off}')
        if 0 <= target < size:
            relatives.setdefault(slot, RelativeTarget(target))
            return (Edge(kind, target), *following), ()
        return (Edge(kind), *following), ("external target",)
    if kind != "return" and (kind == "indirect" or dest.get("kind") in {"absolute", "dynamic"}):
        resolved = targets.pop(pc, ())
        if resolved:
            return (*[Edge(kind, k) for k in resolved], *following), ()
        return (Edge(kind), *following), ("indirect_targets",)
    return (Edge(kind), *following), ()


def _blocks(instructions, labels):
    size = len(instructions)
    leaders = {0, size, *labels.values()}
    for inst in instructions:
        leaders.update(v.instruction for v in inst.slots.values() if isinstance(v, RelativeTarget))
        if any(e.kind != "next" for e in inst.edges):
            leaders.add(inst.id + 1)
            leaders.update(e.target for e in inst.edges if e.target is not None)
    ordered = sorted(leaders)
    return tuple(MachineBlock(start, tuple(range(start, stop)), instructions[stop - 1].edges)
                 for start, stop in zip(ordered, ordered[1:]))


def _normalize_reuse_requirements(required, labels, size):
    if required is None:
        return frozenset()
    if not isinstance(required, Mapping):
        raise ValueError("required_reuse must map instruction IDs or labels to operand slots")
    slot_order = {slot: i for i, slot in enumerate(("Ra", "Rb", "Rc"))}
    requirements = set()
    for target, slots in required.items():
        if isinstance(target, str):
            if target not in labels:
                raise ValueError(f"required_reuse references undefined label {target!r}")
            instruction = labels[target]
        elif type(target) is int:
            instruction = target
        else:
            raise ValueError(f"invalid required_reuse instruction key {target!r}")
        if not 0 <= instruction < size:
            raise ValueError(f"required_reuse instruction {instruction} is out of range")
        if isinstance(slots, str):
            slots = (slots,)
        try:
            slots = tuple(slots)
        except TypeError:
            raise ValueError(
                f"required_reuse[{target!r}] must contain operand slots") from None
        if not slots:
            raise ValueError(f"required_reuse[{target!r}] has no operand slots")
        for slot in slots:
            if not isinstance(slot, str):
                raise ValueError(f"invalid required reuse slot {slot!r}")
            canonical = _REUSE_SLOT_ALIASES.get(slot.lower())
            if canonical is None:
                raise ValueError(f"unknown required reuse slot {slot!r}")
            requirements.add((instruction, canonical))
    return frozenset(sorted(
        requirements,
        key=lambda item: (item[0], slot_order[item[1]])))


def import_sass(source: str, *, controls="observed", instruction_inputs=None,
                indirect_targets=None, required_reuse=None, scoreboard_streams=None,
                completion_waits=None, native_protocol=False, relocated_instructions=()) -> MachineFunction:
    """Import one kernel or a plain sequence, with complete or absent control brackets.

    controls='observed' preserves imported field values without constraining future
    scheduling. As in the assembler, indirect_targets uses labels or instruction IDs.
    relocated_instructions lists PCs with unapplied native text relocations.
    A relocated CALL operand cannot identify a local target before linking.
    native_protocol=True imports protocol waits from a complete observed kernel.
    required_reuse maps labels/instruction IDs to operand slots that the reuse
    planner must preserve or add; see assembler.reuse_planner.
    scoreboard_streams declares logical claims and their threshold, full and list waits.
    None lifts native copy counters or infers a single unambiguous bare stream.
    completion_waits maps consumer IDs to (producer ID, claim field) events
    for caller-supplied memory dependencies in a freely scheduled function.
    """
    from . import _using_arch
    if controls != "observed":
        raise ValueError("imported controls are observations; only controls='observed' is supported")
    matcher, _ = sm120_backend()
    with _using_arch("sm120"):
        program = BoundProgram.parse(source, matcher, unscheduled=True, import_ir=True)
    if instruction_inputs is not None:
        attach_inputs(program, instruction_inputs, matcher.db)
    function = lower_bound_program(program, matcher.db,
                                   indirect_targets=indirect_targets, required_reuse=required_reuse,
                                   completion_waits=completion_waits, relocated_instructions=relocated_instructions)
    streams = native_copy_streams(function) if scoreboard_streams is None else tuple(scoreboard_streams)
    function = replace(function, scoreboard_streams=streams)
    function.check_completion_waits()
    check_streams(function)
    return lift_native_protocol(function) if native_protocol else function


def lower_bound_program(program, db, *, indirect_targets=None, required_reuse=None, completion_waits=None,
                        relocated_instructions=()):
    """Project an already matched sm120 program into the shared scheduling IR."""
    model = model_for(db)
    size = len(program.instructions)
    relocated = frozenset(relocated_instructions)
    if any(type(pc) is not int or not 0 <= pc < size for pc in relocated):
        raise ValueError("relocated instruction index outside the imported function")
    targets = target_indices(program.labels, size, indirect_targets)
    instructions = []
    for pc, (inst, match) in enumerate(zip(program.instructions, program.matches, strict=True)):
        record = match.variant["record"]
        slots = {k: v for k, v in match.slot_map.items()
                 if k not in _CONTROL_SLOTS and k not in _GUARD_SLOTS and k not in _OPEX_REUSE_FIELDS}
        relatives = {}
        for n, group in enumerate(match.operand_groups):
            label = program.label_operands.get((id(inst), n))
            if label is not None:
                slot, = (item["name"] for item in group if not item["modifier"])
                relatives[slot] = RelativeTarget(program.labels[label], label)
        # A numeric reconvergence address also denotes a position in the layout.
        for event in record["events"]:
            if event["kind"] == "reconvergence.arm":
                slot = event["args"]["target"]["slot"]
                off = slots[slot]
                target = pc + 1 + off // 16
                if off % 16 == 0 and 0 <= target <= size:
                    relatives.setdefault(slot, RelativeTarget(target))
        edges, missing = _flow(pc, size, inst, match, targets, relatives, db, pc in relocated)
        slots.update(relatives)
        if any(e.kind == "call" for e in edges):
            missing += ("call summary",)
        indexed = any(e["place"]["kind"] == "indexed" for e in record["effects"])
        unknown_range = indexed and "dynamic_register_range" not in match.inputs
        if unknown_range:
            missing += ("dynamic_register_range",)
        reads, writes, partial, _, conditions = physical_effects(
            inst, match, db, model, strict=not unknown_range)
        site = program.sites.get(id(inst))
        fields = {} if site is not None and site[0] == site[1] else vars(inst.sched).copy()
        if "req_bits" in fields:
            fields["req_bits"] = frozenset(fields["req_bits"])
        connector = record["syntax"]["guard"]
        index = match.slot_map[connector]
        negated = bool(match.slot_map.get(connector + "_not", 0))
        execution = ExecutionPredicate(connector, index, negated,
                                       uses_execution_predicate(record["mnemonic"]))
        word = execution.read_word
        if word is not None:
            # Transfer just the exec role. An explicit predicate operand may
            # consume the same physical word with a different connector.
            reads[word].remove(connector)
            if not reads[word]:
                del reads[word]
        opcode = ".".join([inst.mnemonic, *inst.modifiers]).upper()
        instructions.append(MachineInst(pc, inst.line, match.variant, opcode, slots, execution, reads, writes,
                                        partial, fields, match.inputs, edges, missing,
                                        tuple(o.kind.name for o in inst.operands),
                                        register_operands(inst, match), conditions))
    if targets:
        raise ValueError(f'indirect_targets supplied for non-indirect instructions {sorted(targets)}')
    kernel = program.kernel
    coop = {off // 16: mask for off, mask in zip(program.coop_offsets, program.coop_masks, strict=True)}
    constraints = _normalize_reuse_requirements(
        required_reuse, program.labels, size)
    waits = _builtin_completion_waits(program, instructions)
    for pc, edges in (completion_waits or {}).items():
        combined = [*waits.get(pc, ()), *(tuple(edge) for edge in edges)]
        waits[pc] = tuple(dict.fromkeys(combined))
    return MachineFunction(kernel.name, tuple(kernel.params), kernel.attributes, program.labels,
                           coop, tuple(instructions), _blocks(instructions, program.labels),
                           required_reuse=constraints, completion_waits=waits)


def _builtin_completion_waits(program, instructions):
    if not program.expansions:
        return {}
    waits = {}
    # Builtins supply a complete local protocol. Lift their template waits
    # to producer events before assigning new scoreboard numbers.
    pcs = {id(inst): pc for pc, inst in enumerate(program.instructions)}
    for _, (_, sites) in program.expansions:
        region = {pcs[id(node)] for node, _ in sites}
        for pc in region:
            waits[pc] = []
        for origin in sorted(region):
            inst = instructions[origin]
            for claim in ('wr_sb', 'rd_sb'):
                sb = inst.controls[claim]
                if sb == 7:
                    continue
                pending = [edge.target for edge in inst.edges]
                seen = set()
                while pending:
                    pc = pending.pop()
                    if pc not in region or pc in seen:
                        continue
                    seen.add(pc)
                    use = instructions[pc]
                    if sb in use.controls['req_bits']:
                        waits[pc].append((origin, claim))
                        if use.guard is None:
                            continue
                    pending.extend(edge.target for edge in use.edges)
    return {pc: tuple(edges) for pc, edges in waits.items()}
