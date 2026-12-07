"""Scheduling knowledge for the currently supported automatic target, sm_120."""
import json
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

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


@dataclass(frozen=True)
class ResourceGap:
    """A configured issue gap between two accesses to one physical resource."""
    dependency: str
    resource: str
    producer: str
    consumer: str
    first: str
    second: str
    gap: int
    producer_variant: str | None = None
    consumer_variant: str | None = None
    index: int | None = None

    def matches(self, dep, resource, index, producer, producer_variant,
                consumer, consumer_variant, first, second):
        return (
            (self.dependency, self.resource, self.producer, self.consumer,
             self.first, self.second) ==
            (dep, resource, producer, consumer, first, second)
            and (self.producer_variant is None
                 or self.producer_variant == producer_variant)
            and (self.consumer_variant is None
                 or self.consumer_variant == consumer_variant)
            and (self.index is None or self.index == index)
        )


@dataclass(frozen=True)
class ScoreboardEffects:
    covers: tuple = ()  # (covering claim, protected event field)
    result_wait: str = 'anywhere'
    wait_group: str | None = None
    wait_for_exec: bool = False
    signal_completion: bool = False
    signals: frozenset = frozenset()
    requires: frozenset = frozenset()
    external: frozenset = frozenset()


@dataclass(frozen=True)
class AsyncGroup:
    name: str
    issue: frozenset
    commit: frozenset
    external_commit: frozenset
    use: frozenset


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
        self.effect_rules = defaultdict(dict)
        for record in timing['scoreboard_effects']:
            rule = record.copy()
            selectors = rule.keys() & {'mnemonics', 'forms'}
            if len(selectors) != 1:
                raise ValueError(f'expected one mnemonic or form selector: {record}')
            names = rule.pop(selectors.pop())
            if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
                raise ValueError(f'invalid scoreboard effect selectors: {names}')
            modifiers = tuple(rule.pop('modifiers')) if 'modifiers' in rule else None
            for field in ('signals', 'requires', 'external'):
                if field in rule:
                    rule[field] = frozenset(rule[field])
            if 'covers' in rule:
                pairs = tuple((claim, event) for claim, events in rule['covers'].items() for event in events)
                if any({claim, event} != {'rd_sb', 'wr_sb'} for claim, event in pairs):
                    raise ValueError(f'invalid claim coverage: {record}')
                rule['covers'] = pairs
            if rule.get('result_wait', 'anywhere') not in ('first_access', 'anywhere'):
                raise ValueError(f'unknown wait placement: {record}')
            if not rule.get('external', set()) <= {'wr_sb', 'rd_sb', 'req_bits'}:
                raise ValueError(f'unknown external control field: {record}')
            ScoreboardEffects(**rule)
            for name in names:
                if self.effect_rules[name, modifiers].keys() & rule.keys():
                    raise ValueError(f'overlapping scoreboard effects for {name}')
                self.effect_rules[name, modifiers].update(rule)
        self.async_groups = tuple(AsyncGroup(g['name'], *(frozenset(g[k]) for k in
                                  ('issue', 'commit', 'external_commit', 'use')))
                                  for g in timing['async_groups'])
        for name, rules in self.forms.items():
            for rule in rules:
                if set(rule) - {'modifiers', 'has_modifier', 'operands'}:
                    raise ValueError(f'unknown scheduling form selector for {name}: {rule}')
        self.boards = range(timing['scoreboard_count'])
        self.none = timing['no_claim']
        self.issue_edges = tuple(IssueEdge(**edge) for edge in timing['implicit_issue_edges'])
        self.resource_gaps = tuple(ResourceGap(**rule)
                                   for rule in timing.get('resource_gaps', ()))
        for rule in self.resource_gaps:
            if (rule.dependency not in ('TRUE', 'OUTPUT', 'ANTI') or rule.gap < 1
                    or (rule.index is not None and rule.index < 0)):
                raise ValueError(f'invalid resource gap {rule}')
        self.execution_boundaries = frozenset(timing['execution_boundaries'])
        self.issue_read_connectors = frozenset(timing['issue_read_connectors'])
        self.capacity = timing['claim_capacity']
        self.req_gap = timing['ordinary_wait_gap']
        self.operand_gap = timing['operand_wait_gap']
        self.max_wait = timing['stall_max']['wait']
        self.max_stall = timing['stall_max']['end_group']
        self.layout = timing['control_layout']
        self.order = tuple(allocation['scoreboard_order'])
        self.group_preferences = allocation['group_scoreboards']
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
        group_names = {g.name for g in self.async_groups}
        if (len(group_names) != len(self.async_groups) or set(self.group_preferences) != group_names
                or any(sb not in self.boards for sb in self.group_preferences.values())
                or sorted(self.order) != list(self.boards)):
            raise ValueError('invalid scoreboard allocation preferences')
        if min(self.req_gap, self.operand_gap, self.capacity) < 1:
            raise ValueError('invalid scoreboard timing or capacity')

    @lru_cache(maxsize=None)
    def scoreboard_effects(self, name, variant, modifiers):
        fields = {}
        for selector in (name, variant):
            for mode in (None, modifiers):
                fields.update(self.effect_rules.get((selector, mode), {}))
        return ScoreboardEffects(**fields)

    def form_allowed(self, name, mods, operands):
        if name not in self.forms:
            return True
        mods, operands = list(mods), list(operands)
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
