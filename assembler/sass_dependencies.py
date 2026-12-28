"""Bind matched sm_120 instruction operands to physical words and latency connectors."""
from collections import defaultdict
from dataclasses import dataclass, field

from .scheduling_profile import PROFILE, ScoreboardEffects
from .raw_gap_rules import register_operands
from .sass_effects import physical_effects
from .sass_depcheck import COUPLED, classify, depbar_targets, RD_WR_SCBD, WR_SCBD
from .stall_solver import Gap


_TYPES = {'Register': 'GPR', 'NonZeroRegister': 'GPR', 'UniformRegister': 'UGPR',
          'Predicate': 'PRED', 'UniformPredicate': 'UPRED'}


@dataclass
class Operation:
    name: str
    variant: str
    reads: dict
    writes: dict
    partial: set
    guarded: bool
    conditions: frozenset
    cls: int
    minimum: int
    issue_pipe: str | None
    pipe_gap: int
    group_wait: int | None = None
    threshold: int | None = None
    depbar_drains: frozenset = frozenset()

    manual: bool = False
    raw_endpoints: dict | None = None

    effects: ScoreboardEffects = ScoreboardEffects()
    external_fields: frozenset = frozenset()
    encodable_claims: frozenset = frozenset()

    completion_users: dict = field(default_factory=dict)  # claim field -> consumer PCs from IR
    keep_group_for: tuple[int, str] | None = None  # required reuse producer and source slot

    @classmethod
    def outside_region(cls):
        # Keep physical PCs for layout without importing callee dependencies.
        return cls('', '', {}, {}, set(), False, frozenset(), COUPLED, 1, None, 0)

    def claim_fields(self, event):
        return (event, *(claim for claim, covered in self.effects.covers if covered == event))

    def depbar_waits_for(self, sb):
        return sb == self.group_wait or sb in self.depbar_drains


def bind_instruction(inst, match, db, model):
    variant, slots = match.variant, match.slot_map
    props = match.description['properties'] if match.description else variant['properties']
    return _operation(variant, slots, props, tuple(m.upper() for m in inst.modifiers),
                      tuple(o.kind.name for o in inst.operands),
                      register_operands(inst, match) if model.raw_rules else {},
                      *physical_effects(inst, match, db, model), model)


def machine_operation(inst, match, model):
    return _operation(inst.variant, match.slot_map, inst.variant['properties'],
                      tuple(inst.opcode.split('.')[1:]), inst.operand_kinds, inst.register_operands,
                      inst.reads, inst.writes, inst.partial, inst.exec.consulted and inst.exec.literal is not True,
                      inst.conditions, model)


def _operation(variant, slots, props, modifiers, operand_kinds, registers,
               reads, writes, partial, guarded, conditions, model):
    name = variant['mnemonic']
    kind = props['INSTRUCTION_TYPE']
    if not PROFILE.form_allowed(name, modifiers, operand_kinds):
        raise ValueError(f'unsupported {name} form for automatic scheduling')
    manual = modifiers in PROFILE.manual.get(name, ())
    protocols = PROFILE.protocols.get(name, frozenset()) | PROFILE.protocols.get(variant['class'], frozenset())
    if (name not in PROFILE.supported and not manual) or kind not in PROFILE.kinds:
        raise ValueError(f'unsupported automatic scheduling for {name} ({kind})')
    # Only MIN_WAIT_NEEDED uses this split. Keep the ISA class for register
    # latency, scoreboard and reuse (see notes/sm120/bar_defer_blocking_zh.md).
    fixed = kind == 'INST_TYPE_COUPLED_MATH' and name not in PROFILE.mio_issue_overrides
    issue_pipe = 'fixed' if fixed else 'mio'
    group_wait = None
    drains = frozenset()
    issue_gap = max(0, int(props['MIN_WAIT_NEEDED']))
    minimum = 1
    if name == 'BAR' and 'DEFER_BLOCKING' not in modifiers and (
            'SYNC' in modifiers or 'RED' in modifiers):
        # Blocking SYNC and RED also hold an immediately following fixed issue.
        minimum = max(1, issue_gap)
    if 'operand_wait' in protocols:
        # A younger shared access can issue too early even after a correctly
        # spaced DEPBAR claim. The FE wait needs its own dispatch interval.
        minimum = max(1, issue_gap)
        group_wait = slots.get('sbidx')
        drains = frozenset(sb for sb, threshold in depbar_targets(slots) if threshold == 0)
    cls = classify(kind)
    endpoints = None
    if model.raw_rules:
        if cls == COUPLED:
            endpoints = model.raw_rules.bind(variant, slots, registers, guarded)
        else:
            endpoints = model.raw_rules.bind_decoupled(variant, slots, reads, guarded)
    effects = PROFILE.scoreboard_effects(name, variant['class'], modifiers)
    encodable = {'req_bits'}
    for field, claim in variant.get('record', {}).get('controls', {}).get('claims', {}).items():
        if 'domain' in claim:
            encodable.add({'dst_wr_sb': 'wr_sb', 'src_rel_sb': 'rd_sb'}[field])
    return Operation(name, variant['class'], dict(reads), dict(writes),
                     partial, guarded, conditions,
                     cls, minimum, issue_pipe, issue_gap,
                     group_wait, slots.get('cnt') if group_wait is not None else None, drains,
                     manual, endpoints, effects, effects.external & encodable, frozenset(encodable - {'req_bits'}))


def edge_gap(model, a, b, dep, reg, first, second, adjacent=None):
    """Resolve a lower bound. An unspecified placement requests the search horizon."""
    base = model.gap(dep, reg[0], (a.name, first, a.conditions),
                     (b.name, second, b.conditions))
    floor = max((rule.gap for rule in PROFILE.resource_gaps
                 if rule.matches(dep, reg[0], reg[1], a.name, a.variant,
                                 b.name, b.variant, first, second)), default=0)
    # A variable writer with no numeric register RAW cell is covered by its
    # completion event. All other absent cells need an explicit rule.
    if base is None and (floor or (dep == 'TRUE' and a.cls in (WR_SCBD, RD_WR_SCBD)
                                  and reg[0] in _TYPES.values())):
        base = 0
    reason = f'{dep}({reg[0]}[{reg[1]}]) {a.name}.{first} -> {b.name}.{second}'
    if base is None:
        return None, reason
    if (adjacent is not None and dep == 'TRUE' and reg[0] in _TYPES.values()
            and a.raw_endpoints and b.raw_endpoints):
        producers = a.raw_endpoints.get(('producer', first, reg[0], reg[1]), frozenset())
        consumers = b.raw_endpoints.get(('consumer', second, reg[0], reg[1]), frozenset())
        best = min(((r.gap, r.id) for r in producers & consumers
                    if adjacent or not r.adjacent), default=None)
        if best and max(floor, best[0]) < base:
            resolved = max(floor, best[0])
            return resolved, f'{reason} [{best[1]}: {base} -> {resolved}]'
    return max(floor, base), reason


def dependency_graph(ops, model):
    writers, readers = defaultdict(list), defaultdict(list)
    last_same_pipe = {}
    edges = []

    def connect(i, j, dep, reg, first, second):
        value, reason = edge_gap(model, ops[i], ops[j], dep, reg, first, second, j == i + 1)
        if value is None:
            raise ValueError(f'instructions {i} -> {j}: no latency rule for {reason}')
        edges.append(Gap(i, j, value, reason))

    # Only the latest producer at each required distance can constrain a consumer.
    recent = {edge: {} for edge in PROFILE.issue_edges}
    for j, op in enumerate(ops):
        pipe = op.issue_pipe
        previous = last_same_pipe.get(pipe)
        if previous is not None and ops[previous].pipe_gap > 1:
            edges.append(Gap(previous, j, ops[previous].pipe_gap,
                             f'PIPE({pipe}) {ops[previous].name} -> {op.name}'))
        if pipe is not None:
            last_same_pipe[pipe] = j
        for edge, producers in recent.items():
            if op.name == edge.consumer:
                for gap, i in producers.items():
                    edges.append(Gap(i, j, gap, edge.reason(ops[i])))
            value = edge.gap(model, op)
            if value is not None:
                producers[value] = j

        for reg, roles in op.reads.items():
            for i, previous in writers[reg]:
                for role in roles:
                    connect(i, j, 'TRUE', reg, previous, role)
        for reg, roles in op.writes.items():
            for dep, history in [('OUTPUT', writers), ('ANTI', readers)]:
                for i, previous in history[reg]:
                    for role in roles:
                        connect(i, j, dep, reg, previous, role)
                if reg not in op.partial:
                    history[reg].clear()
            writers[reg].extend((j, role) for role in roles)
        for reg, roles in op.reads.items():
            readers[reg].extend((j, role) for role in roles)
    return edges
