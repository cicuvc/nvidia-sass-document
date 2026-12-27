"""Query liveness and physical occupancy on either side of pressure rewrites."""
from __future__ import annotations

from .allocation_analysis import LIMITS, live_out, tie_roots
from .constraints import word
from .editor_edits import EditError, fields
from .ordering_heuristics import simultaneous


def _spans(numbers):
    """Compact sorted integer runs as half-open intervals."""
    ranges = []
    for n in sorted(numbers):
        if ranges and ranges[-1][1] == n:
            ranges[-1][1] += 1
        else:
            ranges.append([n, n + 1])
    return ranges


def _metadata(kernel, names, plan, allocation):
    roots = tie_roots(kernel)
    fixed = {roots[v] for v in plan.pins.keys() | dict(kernel.pins).keys() if v in roots}
    copies = allocation.copy_aliases
    result = {}
    for v in sorted(names):
        reg = kernel.regs[v]
        info = {"file": reg.file, "width": reg.width, "base": allocation.bindings.get(v),
                "pinned": roots[v] in fixed}
        if v in allocation.word_aliases:
            info["word_alias"] = list(allocation.word_aliases[v])
        if v in copies:
            info["copy_alias"] = copies[v]
        if v in allocation.spills:
            info["spill_offset"] = allocation.spills[v]
        if v in allocation.predicate_spills:
            info["predicate_carrier"] = allocation.predicate_spills[v]
        if v in allocation.rematerialized:
            info["rematerialized"] = True
        result[v] = info
    return result


def _phase(names, kernel, available, allocation):
    logical = dict.fromkeys(LIMITS, 0)
    for v in names:
        r = kernel.regs[v]
        logical[r.file] += r.width
    result = {"values": sorted(names), "virtual_words": logical}
    if allocation is not None:
        occupied = {f: set() for f in LIMITS}
        for v in names:
            # The allocator keeps an aliased tuple's whole aligned span
            # occupied, including while just one scalar member is live.
            if v in allocation.word_aliases:
                v = allocation.word_aliases[v][0]
            reg, base = kernel.regs[v], allocation.bindings[v]
            occupied[reg.file].update(range(base, base + reg.width))
        result.update(pressure={f: len(words) for f, words in occupied.items()},
                      occupied={f: _spans(words) for f, words in occupied.items()},
                      free={f: _spans(available[f] - words) for f, words in occupied.items()})
    return result


def _site(kernel, outgoing, site, plan, compiled, available, allocated):
    for block in kernel.blocks:
        if not block.instructions and block.id == site:
            inst = None
        else:
            inst = next((i for i in block.instructions if i.id == site), None)
            if inst is None:
                continue
        after = set(outgoing[block.id])
        for other in reversed(block.instructions):
            if other is inst:
                break
            after.difference_update(other.defs)
            after.update(other.uses)
        defs, uses = (inst.defs, inst.uses) if inst else ((), ())
        before = (after - set(defs)) | set(uses)
        write = after | (simultaneous(inst) if inst else set())
        result = {
            "scope": "instruction" if inst else "block",
            "block": block.id, "id": inst.id if inst else None,
            "pcs": [pc for pc, name in enumerate(compiled.ids) if name == site],
            "defs": list(defs), "uses": list(uses), "early": bool(inst and inst.early),
            "ties": [list(t) for t in inst.ties] if inst else [],
            "last_reads": sorted(set(uses) - (after - set(defs))),
            "dead_defs": sorted(set(defs) - after),
            "regs": _metadata(kernel, before | write, plan, compiled.allocation),
        }
        if allocated and inst and any(key[0] == site for key in plan.copy_pinned):
            selected = next(i for i in plan.kernel.instructions if i.id == site)
            result["retained_uses"] = list(uses[len(selected.uses):])
        for phase, names in (("before", before), ("write", write), ("after", after)):
            result[phase] = _phase(names, kernel, available, compiled.allocation if allocated else None)
        return result
    raise EditError(f"no liveness site {site!r} at this stage")


def _intervals(kernel, outgoing, names):
    """Split at every definition, including read-modify-write sites."""
    by_reg = {v: [] for v in sorted(names)}
    incoming = {}
    successors = {}
    for block in reversed(kernel.blocks):
        successors[block.id] = block.successors
        reaches_exit = outgoing[block.id] & names
        pending = {v: [] for v in reaches_exit}

        def finish(v, definition):
            reads = pending.pop(v, [])
            out = v in reaches_exit
            reaches_exit.discard(v)
            by_reg[v].append({"block": block.id, "definition": definition,
                              "uses": list(reversed(reads)), "live_in": definition is None,
                              "live_out": out, "dead": not out and not reads})

        for inst in reversed(block.instructions):
            for v in inst.defs:
                if v in names:
                    finish(v, inst.id)
            for v in dict.fromkeys(inst.uses):
                if v in names:
                    pending.setdefault(v, []).append(inst.id)
        incoming[block.id] = set(pending)
        for v in incoming[block.id]:
            finish(v, None)
    for v, intervals in by_reg.items():
        intervals.reverse()
        for segment in intervals:
            if segment["live_out"]:
                segment["live_to"] = [b for b in successors[segment["block"]] if v in incoming[b]]
    return by_reg


def live_view(plan, compiled, max_regs, request):
    selectors = ("id", "reg", "word", "peak")
    fields(request, optional=["base", "stage", *selectors])
    present = request.keys() & set(selectors)
    if len(present) != 1:
        raise EditError("live needs exactly one of id, reg, word or peak")
    selector, = present
    value = request[selector]
    stage = request.get("stage", "allocated")
    if stage not in ("selected", "allocated") or not isinstance(value, str):
        raise EditError("live needs a string selector and stage selected or allocated")
    allocated = stage == "allocated"
    if not allocated and selector in ("peak", "word"):
        raise EditError(f"{selector} needs the allocated stage")
    allocation = compiled.allocation
    kernel = allocation.kernel if allocated else plan.kernel
    outgoing = live_out(kernel)
    limits = LIMITS | {"R": max_regs}
    available = {f: set(range(n)) - set(plan.reserved.get(f, ())) for f, n in limits.items()}
    result = {"stage": stage}
    if selector in ("peak", "id"):
        if selector == "peak":
            if value not in LIMITS:
                raise EditError(f"unknown register file {value!r}")
            result.update(file=value, peak=allocation.pressure[value])
            if value not in allocation.peak_at:
                return dict(result, scope="kernel", id=None)
            value = allocation.peak_at[value]
        result.update(_site(kernel, outgoing, value, plan, compiled, available, allocated))
        return result

    if selector == "reg":
        if value not in kernel.regs:
            raise EditError(f"unknown {stage} register {value!r}")
        names = {value}
    else:
        try:
            file, n = word(value)
        except ValueError as exc:
            raise EditError(str(exc)) from exc
        if n >= LIMITS[file]:
            raise EditError(f"invalid physical word {value!r}")
        names = {v for v, base in allocation.bindings.items()
                 if kernel.regs[v].file == file and base <= n < base + kernel.regs[v].width}
        result.update(word=value, reserved=n in plan.reserved.get(file, ()), in_budget=n < limits[file])
    return dict(result, scope="kernel", regs=_metadata(kernel, names, plan, allocation),
                intervals=_intervals(kernel, outgoing, names))
