"""Concrete issue traces for scenario estimates on a checked physical CFG."""
from __future__ import annotations

from collections import defaultdict

from .editor_scenarios import path_report


# A binary branch at each of N sites can have 2**N paths to the exit.
_MAX_PATHS = 16


def _backedges(cfg):
    """Use DFS ancestry. A branch to an earlier address can still be acyclic."""
    active, visited = {0}, {0}
    stack = [(0, iter(cfg.successors[0]))]
    while stack:
        pc, successors = stack[-1]
        successor = next(successors, None)
        if successor is None:
            active.remove(pc)
            stack.pop()
        elif successor in active:
            yield pc, successor
        elif successor not in visited:
            visited.add(successor)
            active.add(successor)
            stack.append((successor, iter(cfg.successors[successor])))


def _single_path_loop(cfg, predecessors, head, tail):
    # Ignore exits that cannot reach the latch without revisiting the
    # header. A nested backedge or a choice in the body stays explicit.
    reaches, pending = {tail}, [tail]
    while pending:
        pc = pending.pop()
        if pc != head:
            for pred in predecessors[pc]:
                if pred not in reaches:
                    reaches.add(pred)
                    pending.append(pred)
    path, visited = [head], {head}
    while path[-1] != tail:
        inside = [s for s in cfg.successors[path[-1]] if s in reaches]
        if len(inside) != 1 or inside[0] in visited:
            return None
        path.append(inside[0])
        visited.add(inside[0])
    return path


def _exit_paths(targets):
    stack = [(0, iter(targets[0]))]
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


def paths(machine, rows, ops, cfg, controls, scenarios):
    if cfg.linear:
        return [path_report(sorted(cfg.reachable), ops, controls, scenarios, loop=False)]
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
        result = path_report(path, ops, controls, scenarios, loop=loop)
        result["scope"] = "loop" if loop else "path"
        choices = []
        for i, pc in enumerate(path):
            if len(targets[pc]) < 2:
                continue
            to = path[i + 1] if i + 1 < len(path) else path[0] if loop else None
            edge = next(e for e in machine.instructions[pc].edges if e.target == to)
            choices.append({"id": rows[pc]["id"], "part": rows[pc]["part"], "edge": edge.kind})
        result["choices"] = choices
        return result

    result = []
    edges = sorted(_backedges(cfg))
    if edges:
        predecessors = defaultdict(list)
        for pc in sorted(cfg.reachable):
            for successor in cfg.successors[pc]:
                predecessors[successor].append(pc)
        for tail, head in edges:
            path = _single_path_loop(cfg, predecessors, head, tail)
            report = describe(path, True) if path else {
                "scope": "loop", "unsupported": "multiple paths or nested backedges"}
            latch = {"id": rows[tail]["id"], "part": rows[tail]["part"]}
            result.append(dict(report, backedge=[tail, head], latch=latch))
    else:
        for path in _exit_paths(targets):
            if len(result) == _MAX_PATHS:
                for report in result:
                    report["truncated"] = True
                break
            result.append(describe(path, False))
    return result


def _trace_key(path):
    """Identify a trace by stable branch decisions, independent of layout."""
    latch = path.get("latch", {})
    return (path["scope"], latch.get("id"), latch.get("part"),
            tuple((c["id"], c["part"], c["edge"]) for c in path.get("choices", ())))


def path_changes(before, after):
    """Compare unambiguous corresponding traces. Keep unmatched paths visible."""
    old, new = defaultdict(list), defaultdict(list)
    for i, path in enumerate(before):
        old[_trace_key(path)].append(i)
    for i, path in enumerate(after):
        new[_trace_key(path)].append(i)
    matched = set()
    result = []
    for i, previous in enumerate(before):
        key = _trace_key(previous)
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
                costs[name] = None if a is None or b is None else b - a
            delta["scenarios"] = costs
        result.append(delta)
    result.extend({"before": None, "after": i} for i in range(len(after)) if i not in matched)
    return result
