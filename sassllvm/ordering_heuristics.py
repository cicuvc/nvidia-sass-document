"""Alternative list scheduling priorities at the virtual operand boundary."""
from __future__ import annotations

from collections import defaultdict
from heapq import heappop, heappush
from itertools import combinations

from .allocation_analysis import LIMITS
from .render import OPERAND


def simultaneous(inst):
    """Values which occupy a word at the write, even for dead results."""
    values = set(inst.defs)
    if inst.early:
        tied = {inst.uses[k] for _, k in inst.ties}
        values.update(set(inst.uses) - tied)
    return values


def pressure_profile(insts, regs, outgoing):
    """Peak words by file and total live words across issue sites.

    Count words incrementally so a long block with a wide frontier does
    not require copying the complete live set at every instruction.
    """
    live = set()
    count = dict.fromkeys(LIMITS, 0)
    peak = count.copy()
    area = 0

    def add(v):
        if v not in live:
            live.add(v)
            count[regs[v].file] += regs[v].width

    for v in outgoing:
        add(v)
    for inst in reversed(insts):
        for v in simultaneous(inst):
            add(v)
        for file in count:
            peak[file] = max(peak[file], count[file])
        area += sum(count.values()) * (1 + inst.text.count(";"))
        for v in inst.defs:
            live.remove(v)
            count[regs[v].file] -= regs[v].width
        for v in inst.uses:
            add(v)
    for file in count:
        peak[file] = max(peak[file], count[file])
    return peak, area


def reduce_pressure(insts, users, regs, live, *, file=None, reverse_ties=False):
    """Compare two backward priorities with the original order.

    Keeping the smallest one-step growth works well for shared DAGs.
    When all choices grow the frontier, finishing a shallow subtree first
    can avoid opening all the leaves of a reduction at the same time.
    """
    if len(insts) < 2:
        return insts

    def cost(row):
        peak, area = pressure_profile(row, regs, live)
        excess = sum(max(0, n - LIMITS[f]) for f, n in peak.items())
        return excess, peak[file or "R"], sum(peak.values()), area

    trials = [_backwards(insts, users, regs, live.copy(), file, reverse_ties, shallow)
              for shallow in (False, True)]
    return min(*trials, insts, key=cost)


def _backwards(insts, users, regs, live, file, reverse_ties, shallow):
    """Place sinks first, tracking names needed by the committed suffix.

    Prefer a small transient increase and then a small change in the number
    of words live before the instruction. Only re-score ready operations
    affected by a change of liveness. On a retry we can prioritize the
    specific file that ran out of registers.
    """
    predecessors = [[] for _ in insts]
    depth = [1] * len(insts)
    remaining = [len(row) for row in users]
    for i, row in enumerate(users):
        for j, delay in row.items():
            predecessors[j].append(i)
            depth[j] = max(depth[j], depth[i] + delay)

    reads = [set(i.uses) for i in insts]
    defs = [set(i.defs) for i in insts]
    writes = [simultaneous(i) for i in insts]
    heap, watchers = [], defaultdict(set)
    generation = [0] * len(insts)

    def cost(add, drop, temp, target):
        def width(names):
            return sum(regs[v].width for v in names if target is None or regs[v].file == target)
        delta = width(add) - width(drop)
        return max(delta, width(temp)), delta

    def score(i):
        add, drop = reads[i] - live, (defs[i] & live) - reads[i]
        temp = writes[i] - live
        key = cost(add, drop, temp, None)
        if file is not None:
            key = cost(add, drop, temp, file) + key
        if shallow:
            key = (depth[i] if key[0] else 0,) + key
        generation[i] += 1
        heappush(heap, (key, -depth[i], i if reverse_ties else -i, i, generation[i]))

    def enqueue(i):
        for v in reads[i] | defs[i]:
            watchers[v].add(i)
        score(i)

    for i, n in enumerate(remaining):
        if not n:
            enqueue(i)
    result = []
    while heap:
        *_, i, tag = heappop(heap)
        if tag != generation[i]:
            continue
        result.append(insts[i])
        affected = set()
        for v in defs[i] | reads[i]:
            watchers[v].remove(i)
            if (v in live) != (v in reads[i]):
                affected.update(watchers[v])
        live.difference_update(defs[i])
        live.update(reads[i])
        for j in affected:
            score(j)
        for j in predecessors[i]:
            remaining[j] -= 1
            if remaining[j] == 0:
                enqueue(j)
    return tuple(reversed(result))


def _matches(inst, regs):
    """Possible shared inputs at the same position in a matching form.

    This is only a pre-allocation heuristic. The actual collector slots,
    source overwrites and END_GROUP constraints come from the assembler.
    """
    if (inst.effect != "pure" or inst.ties or ";" in inst.text
            or inst.text.lstrip().startswith("@")):
        return ()
    shape = OPERAND.sub("_", "".join(inst.text.split()))
    sources = []
    for pos, match in enumerate(OPERAND.finditer(inst.text)):
        use = int(match[1] or match[2]) - len(inst.defs)
        if not 0 <= use < len(inst.uses):
            continue
        value = inst.uses[use]
        if regs[value].file == "R" and value not in inst.defs:
            width = regs[value].width if match[3] is None else 1
            sources.append(((shape, pos, value, match[3]), width))
    if len(sources) > 3:
        return ()
    return tuple((tuple(k for k, _ in group), sum(w for _, w in group))
                 for n in range(1, len(sources) + 1) for group in combinations(sources, n))


class Ready:
    """Critical-path heap with optional additional queues by source group."""

    def __init__(self, insts, regs, reuse):
        self.heap = []
        self.count = 0
        self.by_input = defaultdict(list)
        self.matches = [_matches(i, regs) for i in insts] if reuse else None
        self.previous = ()
        self.issued = set()

    def push(self, height, index):
        item = -height, index
        heappush(self.heap, item)
        if self.matches is not None:
            for key, _ in self.matches[index]:
                heappush(self.by_input[key], item)
        self.count += 1

    def _best(self, heap):
        while heap and heap[0][1] in self.issued:
            heappop(heap)
        return heap[0] if heap else None

    def pop(self):
        if self.matches is None:
            _, index = heappop(self.heap)
        else:
            # Stay within the current ready set. Avoid adding idle slots
            # solely to obtain a speculative operand reuse opportunity.
            best = (0, self._best(self.heap))
            for key, width in self.previous:
                if item := self._best(self.by_input[key]):
                    best = min(best, (-width, item))
            index = best[1][1]
            self.previous = self.matches[index]
            self.issued.add(index)
        self.count -= 1
        return index

    def __bool__(self):
        return self.count != 0
