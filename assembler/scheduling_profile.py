"""Scheduling knowledge for the currently supported automatic target, sm_120."""
import json
from collections import defaultdict
from dataclasses import dataclass

from .sass_variants import TARGET


@dataclass(frozen=True)
class IssueEdge:
    """An issue-to-issue latency table lookup without a physical register key."""
    dependency: str
    resource: str
    connector: str
    consumer: str

    def gap(self, model, producer):
        return model.gap(self.dependency, self.resource,
                         (producer.name, self.connector, producer.conditions),
                         (self.consumer, self.connector, frozenset()))

    def reason(self, producer):
        return f'{self.dependency}({self.resource}) {producer.name} -> {self.consumer}'


class SchedulingProfile:
    def __init__(self, timing, allocation):
        self.supported = frozenset(timing['supported'])
        self.kinds = frozenset(timing['instruction_types'])
        self.base_pipes = tuple(timing['base_pipes'])
        self.manual = {name: {tuple(mods) for mods in forms}
                       for name, forms in timing['manual_forms'].items()}
        self.forms = timing['forms']
        bindings = defaultdict(set)
        for role, names in timing['protocols'].items():
            for name in names:
                bindings[name].add(role)
        self.protocols = {name: frozenset(roles) for name, roles in bindings.items()}
        for name, rules in self.forms.items():
            for rule in rules:
                if set(rule) - {'modifiers', 'has_modifier', 'operands'}:
                    raise ValueError(f'unknown scheduling form selector for {name}: {rule}')
        self.boards = range(timing['scoreboard_count'])
        self.none = timing['no_claim']
        self.issue_edges = tuple(IssueEdge(**edge) for edge in timing['implicit_issue_edges'])
        self.wait_group = timing['ordinary_wait_group']
        self.capacity = timing['claim_capacity']
        self.req_gap = timing['ordinary_wait_gap']
        self.operand_gap = timing['operand_wait_gap']
        self.max_wait = timing['stall_max']['wait']
        self.max_stall = timing['stall_max']['end_group']
        self.layout = timing['control_layout']
        self.order = tuple(allocation['scoreboard_order'])
        self.copy_sb = allocation['copy_scoreboard']
        self.end_group_at = allocation['end_group_at']
        self.fixed_controls = {}
        for name, control in allocation.get('fixed_controls', {}).items():
            if set(control) != {'stall', 'yield'}:
                raise ValueError(f'invalid fixed control for {name}: expected stall and yield')
            stall, yield_val = int(control['stall']), int(control['yield'])
            if stall < 0 or yield_val not in (0, 1):
                raise ValueError(f'invalid fixed control for {name}: {stall}/{yield_val}')
            if stall == 0 and yield_val != 1:
                raise ValueError(f'invalid fixed control for {name}: DRAIN requires yield=1')
            if stall > (self.max_stall if yield_val else self.max_wait):
                raise ValueError(f'invalid fixed control for {name}: stall={stall}')
            self.fixed_controls[name.upper()] = (stall, yield_val)
        if sorted(self.order) != list(self.boards) or self.copy_sb not in self.boards:
            raise ValueError('invalid scoreboard allocation preferences')
        if min(self.req_gap, self.operand_gap, self.capacity) < 1:
            raise ValueError('invalid scoreboard timing or capacity')

    def form_allowed(self, name, inst):
        if name not in self.forms:
            return True
        mods = [m.upper() for m in inst.modifiers]
        operands = [op.kind.name for op in inst.operands]
        for rule in self.forms[name]:
            if rule.get('modifiers', mods) != mods or rule.get('operands', operands) != operands:
                continue
            if 'has_modifier' not in rule or rule['has_modifier'] in mods:
                return True
        return False

    def yield_for(self, stall):
        return int(stall >= self.end_group_at or stall > self.max_wait)

    def fixed_control(self, name):
        return self.fixed_controls.get(name.upper())

    def field(self, word, name):
        shift, width = self.layout[name]
        return word >> shift & ((1 << width) - 1)


PROFILE = SchedulingProfile(json.loads((TARGET / 'scheduling.json').read_text()),
                            json.loads((TARGET / 'allocation.json').read_text()))
