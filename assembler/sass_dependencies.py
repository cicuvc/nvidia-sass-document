"""Bind matched sm_120 instruction operands to physical words and latency connectors."""
from collections import defaultdict
from dataclasses import dataclass

from .scheduling_profile import PROFILE
from .sass_effects import physical_effects
from .sass_depcheck import COUPLED, classify, depbar_targets, RD_WR_SCBD, WR_SCBD
from .stall_solver import Gap


_TYPES = {'Register': 'GPR', 'NonZeroRegister': 'GPR', 'UniformRegister': 'UGPR',
          'Predicate': 'PRED', 'UniformPredicate': 'UPRED'}


@dataclass
class Operation:
    name: str
    reads: dict
    writes: dict
    partial: set
    guarded: bool
    conditions: frozenset
    cls: int
    minimum: int
    pipes: frozenset
    pipe_gap: int
    group_wait: int | None = None
    depbar_drains: frozenset = frozenset()

    protocols: frozenset = frozenset()
    manual: bool = False
    raw_endpoints: dict | None = None

    def depbar_waits_for(self, sb):
        return sb == self.group_wait or sb in self.depbar_drains


def bind_instruction(inst, match, db, model):
    variant, slots = match.variant, match.slot_map
    name = variant['mnemonic']
    props = match.description['properties'] if match.description else variant['properties']
    kind = props['INSTRUCTION_TYPE']
    if not PROFILE.form_allowed(name, inst):
        raise ValueError(f'unsupported {name} form for automatic scheduling')
    manual = tuple(m.upper() for m in inst.modifiers) in PROFILE.manual.get(name, ())
    protocols = PROFILE.protocols.get(name, frozenset())
    if (name not in PROFILE.supported and not manual) or kind not in PROFILE.kinds:
        raise ValueError(f'unsupported automatic scheduling for {name} ({kind})')
    pipes = frozenset(pipe for pipe in PROFILE.base_pipes
                      if name in model.groups.get(pipe, ()))
    reads, writes, partial, guarded, conditions = physical_effects(inst, match, db, model)
    group_wait = None
    drains = frozenset()
    if 'operand_wait' in protocols:
        group_wait = slots.get('sbidx')
        drains = frozenset(sb for sb, threshold in depbar_targets(slots) if threshold == 0)
    cls = classify(kind)
    endpoints = model.raw_rules.bind(inst, match, guarded) if model.raw_rules and cls == COUPLED else None
    return Operation(name, dict(reads), dict(writes), partial, guarded, conditions,
                     cls, 1, pipes,
                     max(0, int(props['MIN_WAIT_NEEDED'])),
                     group_wait, drains, protocols, manual, endpoints)


def access_gap(model, a, b, dep, reg, first, second):
    value = model.gap(dep, reg[0], (a.name, first, a.conditions),
                      (b.name, second, b.conditions))
    # Missing numeric register RAW cells on variable writers use their
    # completion event. The scoreboard verifier checks the claim and wait.
    if value is None and dep == 'TRUE' and a.cls in (WR_SCBD, RD_WR_SCBD) and reg[0] in _TYPES.values():
        return 0
    return value


def access_reason(a, b, dep, reg, first, second):
    return f'{dep}({reg[0]}[{reg[1]}]) {a.name}.{first} -> {b.name}.{second}'


def edge_gap(model, a, b, dep, reg, first, second, adjacent):
    base = access_gap(model, a, b, dep, reg, first, second)
    reason = access_reason(a, b, dep, reg, first, second)
    if (dep == 'TRUE' and reg[0] in _TYPES.values() and base is not None
            and a.raw_endpoints and b.raw_endpoints):
        producers = a.raw_endpoints.get(('producer', first, reg[0], reg[1]), frozenset())
        consumers = b.raw_endpoints.get(('consumer', second, reg[0], reg[1]), frozenset())
        best = min(((r.gap, r.id) for r in producers & consumers
                    if adjacent or not r.adjacent), default=None)
        if best and best[0] < base:
            return best[0], f'{reason} [{best[1]}: {base} -> {best[0]}]'
    return base, reason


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
        previous = max((last_same_pipe[pipe] for pipe in op.pipes if pipe in last_same_pipe),
                       default=None)
        if previous is not None and ops[previous].pipe_gap > 1:
            pipe = ', '.join(sorted(op.pipes & ops[previous].pipes))
            edges.append(Gap(previous, j, ops[previous].pipe_gap,
                             f'PIPE({pipe}) {ops[previous].name} -> {op.name}'))
        for pipe in op.pipes:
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
