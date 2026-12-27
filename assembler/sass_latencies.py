"""Query the assembler's private dependency model at connector granularity."""
import json
import re
from copy import copy
from collections import defaultdict
from functools import lru_cache
from graphlib import TopologicalSorter
from pathlib import Path
from weakref import ref


@lru_cache(maxsize=8)
def _compiled_rules(catalog_ref, texts):
    """Key by catalog identity without retaining a retired backend."""
    from .raw_gap_rules import RawGapRules
    rules = RawGapRules([json.loads(text) for text in texts], catalog_ref().db)
    rules.freeze_tables()
    return rules


class LatencyModel:
    def __init__(self, config):
        if config['version'] != 1:
            raise ValueError('unsupported latency configuration version')
        self.raw_rules = None
        self.config = config
        self.groups = {}
        groups = config['groups']
        references = {name: [t for _, t in terms if isinstance(t, str)]
                      for name, terms in groups.items()}
        for name in TopologicalSorter(references).static_order():
            terms = groups[name]
            members = set()
            for sign, term in terms:
                subset = self.groups[term] if isinstance(term, str) else term
                if sign == '+':
                    members.update(subset)
                elif sign == '-':
                    members.difference_update(subset)
                else:
                    raise ValueError(f'unknown operation-set operator {sign}')
            self.groups[name] = members
        self.tables = defaultdict(list)
        for table in config['tables']:
            self.tables[table['dependency'], table['resource']].append(table)

    def with_raw_gap_rules(self, path, db, *, catalog=None):
        from .raw_gap_rules import RawGapRules
        paths = path if isinstance(path, (tuple, list)) else [path]
        if not paths:
            raise ValueError('expected at least one latency profile')
        # Read on every request, including same-length edits with restored
        # timestamps. File order and full contents are part of the key.
        texts = tuple(Path(p).read_text() for p in paths)
        model = copy(self)
        if catalog is None:
            model.raw_rules = RawGapRules([json.loads(text) for text in texts], db)
        else:
            if catalog.db is not db:
                raise ValueError('latency profile catalog does not match the database')
            model.raw_rules = copy(_compiled_rules(ref(catalog), texts))
        # These LRU lookups read only the unmodified dependency tables.
        # Bind them to their owner so a cache entry never pins this overlay.
        model.selectors = self.selectors
        model.gap = self.gap
        model.gap_to_unknown = self.gap_to_unknown
        return model

    @lru_cache(maxsize=4096)
    def selectors(self, mnemonic, role, conditions):
        return frozenset(key for key, ep in self.config['endpoints'].items()
                         if mnemonic in self.groups[ep['group']] and role in ep['roles']
                         and (not ep['condition'] or ep['condition'] in conditions))

    @lru_cache(maxsize=8192)
    def gap(self, dependency, resource, producer, consumer):
        """Endpoints are (mnemonic, role, enabled conditions). None means unspecified."""
        rows = self.selectors(*producer)
        cols = self.selectors(*consumer)
        values = []
        for table in self.tables[dependency, resource]:
            for row in table['rows']:
                if rows.isdisjoint(row['endpoints']):
                    continue
                for ids, value in zip(table['columns'], row['values']):
                    if not cols.isdisjoint(ids):
                        values.append(value)
        if not values:
            values = [self.config['defaults'][resource].get(dependency)]
        return self._max_cycles(values)

    @lru_cache(maxsize=4096)
    def gap_to_unknown(self, dependency, resource, producer):
        """Worst numeric cell for a bound producer and an unknown callee operand."""
        rows = self.selectors(*producer)
        values = [self.config['defaults'][resource].get(dependency)]
        for table in self.tables[dependency, resource]:
            for row in table['rows']:
                if not rows.isdisjoint(row['endpoints']):
                    values.extend(row['values'])
        return self._max_cycles(values) or 0

    @staticmethod
    def _max_cycles(values):
        cycles = []
        for value in values:
            if value is None or value == '-':
                continue
            if value == 'ORDERED_ZERO':
                cycles.append(0)
            elif (hard := re.fullmatch(r'HARD\((\d+)\)', str(value))):
                cycles.append(int(hard[1]))
            else:
                cycles.append(int(value))
        return max(cycles, default=None)


@lru_cache(maxsize=1)
def sm120_model():
    path = Path(__file__).with_name('latencies') / 'sm120.dependencies.json'
    return LatencyModel(json.loads(path.read_text()))


def model_for(db):
    """Use the dependency tables supplied by the selected backend."""
    return db["latency_model"] if "latency_model" in db else sm120_model()
