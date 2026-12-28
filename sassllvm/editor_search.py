"""Generate small, reproducible edit batches for the interactive search API."""
from __future__ import annotations

from collections import defaultdict, deque

from .allocation_analysis import tie_roots
from .editor_edits import EditError, locate, order_options
from .editor_live import live_view
from .ordering import STRATEGIES, dependencies, fixed_dependencies, shared_words
from .phi_split import windows as phi_windows


def _bounds(plan, block, interleave="none"):
    clobbers = plan.clobbers
    fixed = shared_words(plan.kernel, plan.pins, clobbers=clobbers)
    edges = dependencies(block, plan.order_locks, interleave=interleave)
    return edges + fixed_dependencies(block, fixed, clobbers=clobbers)


def _move(site, target, interleave):
    edit = {"op": "move", "id": site, "before": target}
    if interleave != "none":
        edit["interleave"] = interleave
    return edit


def fill_edits(plan, before, *, depth=1, interleave="none"):
    """Move a ready operation, its dependencies or a short ready sequence.

    For each possible final instruction consider its minimal predecessor
    closure and one larger group of nearby ready closures. Preserve source
    order inside batches. Never enumerate all subsets of the ready set.
    """
    block, index = locate(plan.kernel, before)
    insts = block.instructions
    positions = {i.id: n for n, i in enumerate(insts)}
    parents = defaultdict(set)
    for edge in _bounds(plan, block, interleave):
        if positions[edge.before] >= index:
            parents[positions[edge.after]].add(positions[edge.before])

    def edits(group):
        return [_move(insts[n].id, before, interleave) for n in sorted(group)]

    movable = set()
    recent = deque(maxlen=min(depth - 1, len(insts)))
    for i in range(index + 1, len(insts)):
        if not parents[i] <= movable:
            continue
        group = {i}
        pending = [i]
        while pending and len(group) <= depth:
            new = parents[pending.pop()] - group
            pending.extend(new)
            group.update(new)
        if len(group) > depth:
            continue
        movable.add(i)
        yield edits(group)
        if depth == 1:
            continue
        batch = group.copy()
        for other in recent:
            if len(batch) == depth:
                break
            if len(other | batch) <= depth:
                batch.update(other)
        if len(batch) > len(group):
            yield edits(batch)
        recent.appendleft(group)


def hoist_edits(plan, site, *, depth=1, interleave="none"):
    """Move a producer earlier, taking only its required predecessors.

    Scan candidate anchors backward. Crossing a predecessor increases the
    size of the minimal group, creating a new range of possible anchors.
    Try the earliest position for each group size before its later ones.
    """
    block, index = locate(plan.kernel, site)
    insts = block.instructions
    positions = {i.id: n for n, i in enumerate(insts)}
    parents = defaultdict(set)
    for edge in _bounds(plan, block, interleave):
        parents[positions[edge.after]].add(positions[edge.before])
    required, group, windows = {index}, [], deque()
    right = index
    locks = plan.order_locks
    for i in range(index, -1, -1):
        if i not in required:
            continue
        if i + 1 <= right:
            windows.append((i + 1, right, len(group)))
        if len(group) == depth or insts[i].id in locks:
            break
        required.update(parents[i])
        group.append(i)
        right = i - 1
    else:
        if right >= 0:
            windows.append((0, right, len(group)))

    while windows:
        start, end, size = windows.popleft()
        yield [_move(insts[n].id, insts[start].id, interleave)
               for n in reversed(group[:size])]
        if start < end:
            windows.append((start + 1, end, size))


def _neighbors(plan, block, target):
    """Try a nearby operand reuse opportunity within the legal move interval."""
    insts = block.instructions
    inst = insts[target]
    positions = {i.id: n for n, i in enumerate(insts)}
    edges = _bounds(plan, block)
    low = max((positions[e.before] + 1 for e in edges if e.after == inst.id), default=0)
    high = min((positions[e.after] - 1 for e in edges if e.before == inst.id), default=len(insts) - 1)
    for gap in range(2, max(target + 1, len(insts) - target)):
        for other, side in ((target - gap, "after"), (target + gap, "before")):
            if not 0 <= other < len(insts):
                continue
            dest = other + 1 if other < target else other - 1
            if low <= dest <= high and set(inst.uses).intersection(insts[other].uses):
                yield [{"op": "move", "id": inst.id, side: insts[other].id}]


def _active_operands(plan):
    """Avoid proposing a pin that contradicts an existing local binding."""
    if not plan.operand_bindings:
        return set()
    sites = {i.id: i for i in plan.kernel.instructions}
    return {(sites[site].uses if role == "use" else sites[site].defs)[index]
            for site, role, index in plan.operand_bindings}


def _parity_edits(plan, inst, rows, compiled, max_regs, *, copy_pinned):
    """Try global pins and local copies to the less occupied bank.

    Use the operands after pressure rewrites to locate the busy words.
    A spilled value may still benefit from an operand-local assignment.
    """
    hot = set()
    for row in rows:
        banks = row["banks"]
        for parity in ("even", "odd"):
            remaining = set(banks[parity]) - set(banks["reused"])
            if len(remaining) > 1:
                hot.update(remaining)
    if not hot:
        return
    allocation = compiled.allocation
    live = live_view(plan, compiled, max_regs, {"op": "live", "id": inst.id})
    local = {n for a, b in live["before"]["free"]["R"] for n in range(a, b)}
    if live["early"] or ";" in inst.text:
        local.intersection_update(n for a, b in live["write"]["free"]["R"] for n in range(a, b))
    roots = tie_roots(plan.kernel)
    pinned = {roots[v] for v in plan.pins}
    bound = {roots[v] for v in _active_operands(plan)}
    editable = not (inst.id in plan.locked or inst.id in plan.proofs or inst.ties
                    or set(inst.uses).intersection(inst.defs)
                    or (inst.effect == "inline" and any(roots[v] in pinned for v in inst.defs + inst.uses)))
    unavailable = set(plan.reserved.get("R", ()))
    occupied = set()
    for v, base in allocation.bindings.items():
        reg = allocation.kernel.regs[v]
        if reg.file == "R":
            occupied.update(range(base, base + reg.width))
            if v in plan.pins:
                unavailable.update(range(base, base + reg.width))
    for v in dict.fromkeys(inst.uses):
        reg = plan.kernel.regs[v]
        fixed = roots[v] in pinned
        if reg.file != "R" or reg.width != 1 or (fixed and not copy_pinned):
            continue
        indices = [i for i, name in enumerate(inst.uses) if name == v]
        if any((inst.id, "use", i) in plan.operand_bindings for i in indices):
            continue
        if len(live["uses"]) != len(inst.uses) + len(live.get("retained_uses", ())):
            continue
        current = allocation.bindings[live["uses"][indices[0]]]
        if current not in hot:
            continue
        if editable:
            base = next((i for i in range(1 - current % 2, max_regs, 2) if i in local), None)
            if base is not None:
                extra = {"copy_pinned": True} if fixed else {}
                yield [{"op": "bind_operand", "id": inst.id, "role": "use", "index": i, "base": base, **extra}
                       for i in indices]
        if fixed or v not in allocation.bindings or roots[v] in bound:
            continue
        candidates = [i for i in range(1 - current % 2, max_regs, 2) if i not in unavailable]
        for free in (True, False):
            base = next((i for i in candidates if (i not in occupied) == free), None)
            if base is not None:
                yield [{"op": "pin", "reg": v, "base": base}]


def tune_edits(plan, site, rows, compiled, max_regs, *, copy_pinned=False):
    block, index = locate(plan.kernel, site)
    inst = block.instructions[index]
    target_rows = [r for r in rows if r["id"] == site]
    if inst.origin == "PHI":
        for split, window in phi_windows(plan.kernel, plan.pins, plan.phi_protected):
            if site != split.header and site not in split.rewritten:
                continue
            fixed = plan.phi_saves.get(split.header)
            if fixed:
                yield [{"op": "release_phi_save", "id": split.header}]
            for anchor in reversed(window):
                if anchor.id != fixed:
                    yield [{"op": "place_phi_save", "id": split.header, "before": anchor.id}]
    if not plan.options["writeback_aware"] and any(
            row.get("writeback", {}).get("conflict") for row in target_rows):
        yield [{"op": "options", "writeback_aware": True}]
    if not plan.options["bank_aware"] or not plan.options["reuse"]:
        yield [{"op": "options", "bank_aware": True, "reuse": True}]
    if site not in plan.locked and site not in plan.proofs:
        for n in range(len(inst.alternatives) + 1):
            if n != plan.choices.get(site, 0):
                yield [{"op": "select", "id": site, "choice": n}]
    for row in target_rows:
        slots = [slot for slot, info in row["reuse_info"].items() if info["kind"] == "candidate"]
        if slots:
            yield [{"op": "require_reuse", "id": site, "part": row["part"], "slots": slots}]
    yield from _parity_edits(plan, inst, target_rows, compiled, max_regs, copy_pinned=copy_pinned)
    if site not in plan.order_locks:
        yield from _neighbors(plan, block, index)


def order_edits(plan, request):
    """Compare all heuristics with the supplied order on ties."""
    scope = {k: request[k] for k in ("block", "pressure_file", "interleave") if k in request}
    pressure = order_options(plan.kernel, dict(scope, strategy="pressure"))
    scope.pop("pressure_file", None)
    # Rank the unchanged order first when costs coincide.
    yield [{"op": "order", "strategy": "source", **scope}]
    for strategy in STRATEGIES:
        if strategy != "source":
            opts = pressure if strategy == "pressure" else dict(scope, strategy=strategy)
            yield [{"op": "order", **opts}]


def rank_options(request, baseline):
    """Validate a ranking against the baseline before compiling candidates."""
    defaults = {"tune": "banks", "orders": "stalls", "fuse": "size"}
    objective = request.get("objective", defaults.get(request["op"]))
    if objective is None and "objective" not in request and not (
            request.keys() & {"pressure_file", "scenario", "path"}):
        return {}
    if objective not in ("banks", "pressure", "stalls", "cycles", "size"):
        raise EditError(f"unknown objective {objective!r}")
    options = {"objective": objective}
    if "pressure_file" in request and objective != "pressure":
        raise EditError("pressure_file needs the pressure objective")
    if request.keys() & {"scenario", "path"} and objective != "cycles":
        raise EditError("scenario and path need the cycles objective")
    if objective == "pressure":
        file = request.get("pressure_file", "R")
        if file not in ("R", "P", "UR"):
            raise EditError("pressure_file must be one of R, P or UR")
        options["pressure_file"] = file
    if objective == "cycles":
        scenario = request.get("scenario")
        if not isinstance(scenario, str) or scenario not in request.get("scenarios", {}):
            raise EditError("cycles needs a scenario name from the supplied scenarios")
        paths = baseline["paths"]
        if "path" not in request and "pattern" not in request and len(paths) != 1:
            raise EditError(f"choose a path index among the {len(paths)} baseline paths")
        path = len(paths) - 1 if "pattern" in request else request.get("path", 0)
        if type(path) is not int or not 0 <= path < len(paths):
            raise EditError(f"invalid path index {path!r}")
        estimate = paths[path].get("scenarios", {}).get(scenario, {})
        if estimate.get("cycles") is None:
            reason = paths[path].get("unsupported") or estimate.get("unsupported") or estimate.get("missing")
            raise EditError(f"baseline path {path} has no cycle estimate for {scenario!r} ({reason})")
        options.update(scenario=scenario, path=path)
    return options


def _cycles(trial, scenario, path):
    if trial["ok"] and (i := trial["delta"]["paths"][path]["after"]) is not None:
        cost = trial["summary"]["paths"][i].get("scenarios", {}).get(scenario, {})
        return cost.get("cycles")


def rank_trials(response, options):
    if not options:
        return
    trials = response["candidates"]
    ranked = [(_score(trial, **options), trial) for trial in trials]
    ranked.sort(key=lambda pair: pair[0])
    trials[:] = [trial for _, trial in ranked]
    response.update(options)
    baseline_cycles = None
    if options["objective"] == "cycles":
        name, path = options["scenario"], options["path"]
        baseline_cycles = response["baseline"]["paths"][path]["scenarios"][name]["cycles"]
        response["baseline_cycles"] = baseline_cycles
        response["candidate_cycles"] = [_cycles(t, name, path) for t in trials]
    metrics = _metrics(response["baseline"], options["objective"],
                       options.get("pressure_file", "R"), baseline_cycles)
    response["score_fields"] = list(metrics)
    response["baseline_score"] = list(metrics.values())
    response["candidate_scores"] = [list(score[1:]) if score[0] == 0 else None for score, _ in ranked]


def _score(trial, objective, pressure_file="R", scenario=None, path=None):
    """Rank measured static indicators. Retain failures and tradeoffs."""
    if not trial["ok"]:
        return (2,)
    value = _cycles(trial, scenario, path) if objective == "cycles" else None
    if objective == "cycles" and value is None:
        return (1,)
    return (0, *_metrics(trial["summary"], objective, pressure_file, value).values())


def _metrics(summary, objective, pressure_file, value):
    banks = summary["banks"]
    a = summary["allocation"]
    stalls = {"static_stall_sum": summary["static_stall_sum"], "banks.hot_conflicts": banks["hot_conflicts"],
              "allocation.usage.R": a["usage"]["R"]}
    if objective == "cycles":
        return {"cycles": value, **stalls}
    if objective == "pressure":
        return {"allocation.frame_size": a["frame_size"],
                "allocation.predicate_spill_count": len(a["predicate_spills"]),
                f"allocation.pressure.{pressure_file}": a["pressure"][pressure_file],
                f"allocation.usage.{pressure_file}": a["usage"][pressure_file],
                "total_peak_words": sum(a["pressure"].values()), "static_stall_sum": summary["static_stall_sum"]}
    if objective == "stalls":
        return stalls
    if objective == "size":
        return {"emitted_count": summary["emitted_count"], **stalls}
    return {"banks.hot_conflicts": banks["hot_conflicts"], "banks.hot_cycles": banks["hot_cycles"],
            "banks.conflicts": banks["conflicts"], "static_stall_sum": summary["static_stall_sum"],
            "allocation.usage.R": a["usage"]["R"]}
