"""Concrete issue traces for scenario estimates on a checked physical CFG."""
from __future__ import annotations

from collections import defaultdict

from .editor_latency import difference

# A binary branch at each of N sites can have 2**N paths to the exit.
_MAX_PATHS = 16


def _backedges(successors, start):
    """Use DFS ancestry. A branch to an earlier address can still be acyclic."""
    active, visited = {start}, {start}
    stack = [(start, iter(successors[start]))]
    while stack:
        pc, choices = stack[-1]
        successor = next(choices, None)
        if successor is None:
            active.remove(pc)
            stack.pop()
        elif successor in active:
            yield pc, successor
        elif successor not in visited:
            visited.add(successor)
            active.add(successor)
            stack.append((successor, iter(successors[successor])))


def _loop_targets(cfg, predecessors, head, tail):
    """Build the routes that end in this latch during one iteration.

    A different edge returning to the same header is another iteration
    boundary. Exclude it, and exclude exits that cannot reach this latch.
    Reject an inner cycle because no trip count is known for it.
    """
    reaches, pending = {tail}, [tail]
    while pending:
        pc = pending.pop()
        if pc != head:
            for pred in predecessors[pc]:
                if pred not in reaches:
                    reaches.add(pred)
                    pending.append(pred)
    targets = {pc: tuple(s for s in cfg.successors[pc] if s in reaches and s != head)
               for pc in reaches if pc != tail}
    targets[tail] = ()
    if next(_backedges(targets, head), None) is not None:
        return None
    targets[tail] = (None,)
    return targets


def _exit_paths(targets, start):
    stack = [(start, iter(targets[start]))]
    while stack:
        pc, choices = stack[-1]
        try:
            successor = next(choices)
        except StopIteration:
            stack.pop()
            continue
        if successor is None:
            yield [item[0] for item in stack]
        else:
            stack.append((successor, iter(targets[successor])))


def paths(machine, rows, cfg):
    if cfg.linear:
        return [{"scope": "linear", "path": sorted(cfg.reachable)}]
    if not cfg.reachable:
        return []
    if cfg.opaque_calls or cfg.drains:
        return [{"scope": "path", "unsupported": "opaque transfer"}]

    targets = {}
    for pc in cfg.reachable:
        successors = cfg.successors[pc]
        # The gap solver needs only in-kernel successors. Include the
        # terminating outcome of a conditional EXIT in trace enumeration.
        terminal = any(e.kind in ("exit", "trap", "return") for e in machine.instructions[pc].edges)
        targets[pc] = successors + ((None,) if terminal or not successors else ())

    def describe(path, loop):
        result = {"scope": "loop" if loop else "path", "path": path}
        choices = []
        for i, pc in enumerate(path):
            if len(targets[pc]) < 2:
                continue
            to = path[i + 1] if i + 1 < len(path) else path[0] if loop else None
            edge = next(e for e in machine.instructions[pc].edges if e.target == to)
            choices.append({"id": rows[pc]["id"], "part": rows[pc]["part"], "edge": edge.kind})
        result["choices"] = choices
        return result

    def bounded(routes, start, loop):
        reports = []
        for path in _exit_paths(routes, start):
            if len(reports) == _MAX_PATHS:
                for report in reports:
                    report["truncated"] = True
                break
            reports.append(describe(path, loop))
        return reports

    result = []
    edges = sorted(_backedges(cfg.successors, 0))
    if edges:
        predecessors = defaultdict(list)
        for pc in sorted(cfg.reachable):
            for successor in cfg.successors[pc]:
                predecessors[successor].append(pc)
        for tail, head in edges:
            routes = _loop_targets(cfg, predecessors, head, tail)
            reports = bounded(routes, head, True) if routes else [
                {"scope": "loop", "unsupported": "nested backedge"}]
            latch = {"id": rows[tail]["id"], "part": rows[tail]["part"]}
            for report in reports:
                if len(reports) > 1:
                    report["iteration_pattern"] = "repeat"
                result.append(dict(report, backedge=[tail, head], latch=latch))
    else:
        result = bounded(targets, 0, False)
    return result


def _trace_key(path, routes):
    """Identify a trace by stable branch decisions, independent of layout."""
    if "pattern" in path:
        return ("pattern", tuple(_trace_key(routes[i], routes) for i in path["pattern"]))
    latch = path.get("latch", {})
    return (path["scope"], latch.get("id"), latch.get("part"),
            tuple((c["id"], c["part"], c["edge"]) for c in path.get("choices", ())))


def path_changes(before, after):
    """Compare unambiguous corresponding traces. Keep unmatched paths visible."""
    old, new = defaultdict(list), defaultdict(list)
    for i, path in enumerate(before):
        old[_trace_key(path, before)].append(i)
    for i, path in enumerate(after):
        new[_trace_key(path, after)].append(i)
    matched = set()
    result = []
    for i, previous in enumerate(before):
        key = _trace_key(previous, before)
        if len(old[key]) != 1 or len(new[key]) != 1:
            result.append({"before": i, "after": None})
            continue
        j, = new[key]
        matched.add(j)
        current = after[j]
        delta = {"before": i, "after": j}
        if "encoded_cycles" in previous and "encoded_cycles" in current:
            delta["encoded_cycles"] = current["encoded_cycles"] - previous["encoded_cycles"]
            costs = {}
            for name, estimate in previous["scenarios"].items():
                a, b = estimate["cycles"], current["scenarios"][name]["cycles"]
                costs[name] = None if a is None or b is None else difference(b, a)
            delta["scenarios"] = costs
        result.append(delta)
    result.extend({"before": None, "after": i} for i in range(len(after)) if i not in matched)
    return result
