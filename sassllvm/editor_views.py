"""Read-only projections of a selected kernel or its checked physical rows."""
from __future__ import annotations

from dataclasses import asdict

from .editor_edits import EditError, interleave_option
from .editor_timing import summarize_writeback
from .ordering import dependencies, fixed_dependencies, memory_space, shared_words
from .ordering_staging import staging_group
from .reuse import records
from .warp import data_collective


VIEW_FIELDS = ("ids", "offset", "limit", "around", "compact")


def _page(items, request, key):
    if request.get("compact", False) is False and not any(
            k in request for k in ("ids", "offset", "limit", "around")):
        return items, None
    offset = request.get("offset", 0)
    limit = request.get("limit", 15 if "around" in request else max(1, len(items)))
    compact = request.get("compact", False)
    if type(offset) is not int or offset < 0:
        raise EditError("offset must be a nonnegative integer")
    if type(limit) is not int or limit <= 0:
        raise EditError("limit must be a positive integer")
    if type(compact) is not bool:
        raise EditError("compact must be a boolean")
    total = len(items)
    if "ids" in request:
        ids = set(request["ids"])
        items = [x for x in items if key(x) in ids]
    if "around" in request:
        if "offset" in request:
            raise EditError("use either around or offset")
        anchor = request["around"]
        i = next((n for n, item in enumerate(items) if key(item) == anchor), None)
        if i is None:
            raise EditError(f"no matching row around {anchor!r}")
        offset = max(0, min(i - limit // 2, len(items) - limit))
    page = items[offset:offset + limit]
    return page, {"total": total, "matching": len(items), "offset": offset, "count": len(page),
                  "next_offset": offset + limit if offset + limit < len(items) else None,
                  "compact": compact}


def _subset(data, visible):
    return data if visible is None else {k: v for k, v in data.items() if k in visible}


def allocation(compiled, sites=None, variables=()):
    a = compiled.allocation
    result = {"pressure": a.pressure, "peak_at": a.peak_at, "usage": a.usage,
              "frame_size": a.frame_size, "spills": a.spills, "predicate_spills": a.predicate_spills,
              "rematerialized": list(a.rematerialized), "coalesced": list(a.coalesced),
              "bindings": a.bindings}
    result["coalesced_words"] = {k: list(v) for k, v in _subset(a.coalesced_words, sites).items()}
    result["word_aliases"] = a.word_aliases
    result["copy_aliases"] = a.copy_aliases
    visible = set(variables or ())
    splits = [s for s in a.phi_splits if sites is None or
              not sites.isdisjoint((s.header, s.save, s.before, s.update, *s.rewritten)) or
              not visible.isdisjoint((s.current, s.incoming, s.target))]
    result["phi_splits"] = [dict(asdict(s), loop=list(s.loop), rewritten=list(s.rewritten),
                                 pcs=[pc for pc, key in enumerate(compiled.ids) if key == s.save])
                            for s in splits]
    if a.writeback is not None:
        result["writeback"] = summarize_writeback(a.writeback)
        result["initial_writeback"] = (summarize_writeback(a.initial_writeback)
                                       if a.initial_writeback is not None else None)
    if sites is not None:
        for split in splits:
            visible.update((split.current, split.incoming, split.target, split.save))
        for inst in a.kernel.instructions:
            if inst.id in sites:
                visible.update(inst.defs + inst.uses)
        result["binding_count"] = len(a.bindings)
        result["bindings"] = _subset(a.bindings, visible)
        result["word_aliases"] = {v: lane for v, lane in a.word_aliases.items()
                                  if v in visible or lane[0] in visible}
        result["copy_aliases"] = {v: rep for v, rep in result["copy_aliases"].items()
                                  if v in visible or rep in visible}
    return result


def _virtual_row(block, inst, plan, catalog, slots, removed, compact, region):
    choices = catalog.get(inst.id, ()) if region is None else ()
    row = {"id": inst.id, "block": block, "defs": list(inst.defs), "uses": list(inst.uses),
           "effect": inst.effect, "origin": inst.origin, "text": inst.text,
           "pcs": slots.get(inst.id, []),
           "choice": None if inst.id in plan.proofs else plan.choices.get(inst.id, 0)}
    if inst.word_copies:
        row["parts"] = [i for i in range(len(inst.word_copies)) if i not in removed.get(inst.id, ())]
    if data_collective(inst):
        row["data_collective"] = True
    if group := staging_group(inst):
        row["interleave_group"] = group
    if inst.effect in ("load", "store"):
        row["memory_space"] = memory_space(inst)
    if region is not None:
        row.update(region=region, choice=None)
    if compact:
        row["choice_count"] = len(choices)
    else:
        row.update(choices=list(choices), flags=inst.flags, early=inst.early,
                   ties=[list(t) for t in inst.ties], remat=inst.remat, copy=inst.copy)
        if inst.word_copies:
            row["word_copies"] = [list(hint) for hint in inst.word_copies]
    return row


def inspect_view(plan, initial, catalog, compiled, max_regs, request):
    kernel = plan.kernel
    interleave = interleave_option(request)
    items, page = _page(kernel.instructions, request, lambda i: i.id)
    compact = request.get("compact", False)
    sites = {i.id for i in items} if page else None
    visible = {v for i in items for v in i.defs + i.uses} if page else None
    padding = compiled.padding
    slots = {}
    for pc, site in enumerate(compiled.ids):
        if sites is None or site in sites or site in padding:
            slots.setdefault(site, []).append(pc)

    def incident(edges):
        return [asdict(e) for e in edges if sites is None or e.before in sites or e.after in sites]

    regions = plan.region_members
    proof_sites = None if sites is None else sites | {regions[s] for s in sites & regions.keys()}
    blocks, insts = [], []
    clobbers = plan.clobbers if not compact else {}
    fixed = shared_words(kernel, plan.pins, clobbers=clobbers) if not compact else {}
    for b in kernel.blocks:
        selected = b.instructions if sites is None else [i for i in b.instructions if i.id in sites]
        if sites is not None and not selected:
            continue
        block = {"id": b.id, "successors": list(b.successors)}
        if not compact:
            block.update(dependencies=incident(dependencies(b, plan.order_locks, interleave=interleave)),
                         fixed_dependencies=incident(fixed_dependencies(b, fixed, clobbers=clobbers)))
        blocks.append(block)
        insts.extend(_virtual_row(b.id, i, plan, catalog, slots, compiled.allocation.coalesced_words,
                                  compact, regions.get(i.id)) for i in selected)
    result = {"kernel": kernel.name, "params": kernel.params, "blocks": blocks,
              "shared": kernel.shared, "constant3_bytes": len(kernel.constant3) // 2,
              "private_bytes": kernel.private_bytes,
              "aliases": _subset(dict(kernel.aliases), visible),
              "instructions": insts,
              "regs": {v: asdict(reg) for v, reg in _subset(kernel.regs, visible).items()},
              "max_regs": max_regs, "schedule_mode": compiled.schedule_mode, "interleave": interleave,
              "scoreboards": plan.scoreboards,
              "pins": plan.pins, "reserved": plan.reserved,
              "hard_pins": initial.pins, "hard_reserved": initial.reserved,
              "required_reuse": records(plan.required_reuse),
              "hard_required_reuse": records(initial.required_reuse),
              "locked": sorted(plan.locked), "options": plan.options, "phi_saves": plan.phi_saves,
              "order_locks": sorted(plan.order_locks), "proofs": _subset(plan.proofs, proof_sites),
              "allocation": allocation(compiled, sites, visible)}
    if padding and not compact:
        result["padding"] = [{"id": key, "origin": value, "pcs": slots[key]}
                             for key, value in padding.items()]
    if page:
        result["page"] = dict(page, unit="selected", physical_count=len(compiled.ids),
                              block_count=len(kernel.blocks), reg_count=len(kernel.regs),
                              padding_count=len(padding))
    return result


def _compact_path(path):
    if "path" not in path:
        return path
    pcs = path["path"]
    result = {k: v for k, v in path.items() if k != "path"}
    result["length"] = len(pcs)
    if pcs:
        result.update(first_pc=pcs[0], last_pc=pcs[-1])
    return result


def check_view(report, plan, compiled, request):
    rows, page = _page(report["rows"], request, lambda row: row["id"])
    result = dict(report, options=plan.options, proofs=plan.proofs, phi_saves=plan.phi_saves,
                  required_reuse=records(plan.required_reuse), rows=rows)
    if page:
        result.update(page=dict(page, unit="physical"), row_count=page["total"])
    if request.get("compact", False):
        sites = {r["id"] for r in rows}
        blocks = {r["block"] for r in rows}
        result.update(
            proofs=_subset(plan.proofs, sites),
            allocation=allocation(compiled, sites),
            paths=[_compact_path(p) for p in report["paths"]],
            blocks=[{k: v for k, v in b.items() if k != "incoming"}
                    for b in report["blocks"] if b["start"] in blocks],
            rows=[_compact_physical(r) for r in rows])
    return result


def trace_view(report, request):
    rows, page = _page(report["rows"], request, lambda row: row["id"])
    if page is None:
        return report
    if page["compact"]:
        rows = [dict(row, claims=[c for c in row["claims"] if c["limiting"]]) for row in rows]
    return dict(report, rows=rows, page=dict(page, unit="trace"), row_count=page["total"])


def _compact_physical(row):
    keys = ("id", "part", "pc", "block", "origin", "sass", "issue", "distance", "idle_before", "reuse")
    item = {k: row[k] for k in keys}
    item["banks"] = {k: row["banks"][k] for k in ("conflicts", "hot_conflicts")}
    if "writeback" in row:
        item["writeback"] = {k: row["writeback"][k] for k in ("matching", "conflict")}
    return item


def allocation_counts(a):
    return {"spill_count": len(a["spills"]), "predicate_spill_count": len(a["predicate_spills"]),
            "rematerialized_count": len(a["rematerialized"])}


def _compact_summary(report):
    a = report["allocation"]
    counts = allocation_counts(a)
    counts.update({k: a[k] for k in ("pressure", "peak_at", "usage", "frame_size")})
    return dict(report, allocation=counts, paths=[_compact_path(p) for p in report["paths"]])


def transaction_view(result, request):
    """Project a search or edit response without mutating any cached rows."""
    compact = request.get("compact", False)
    ids = set(request["ids"]) if "ids" in request else None
    if ids is None and not compact:
        return result

    def project(trial):
        if not trial.get("ok", True):
            return trial
        view = trial.copy()
        if "candidates" in trial:
            view["candidates"] = [project(c) for c in trial["candidates"]]
        if "changes" in trial:
            changes = trial["changes"]
            rows = changes["rows"]
            visible = rows if ids is None else [r for r in rows if r["id"] in ids]
            if compact:
                visible = [dict(row, **{k: _compact_physical(row[k]) if row[k] else None
                                       for k in ("before", "after")}) for row in visible]
                detail = {"binding_count": len(changes["bindings"])}
            else:
                detail = {"bindings": changes["bindings"]}
            view["changes"] = dict(detail, rows=visible, row_count=len(rows))
        if compact:
            for key in ("summary", "baseline"):
                if key in trial:
                    view[key] = _compact_summary(trial[key])
            for key in ("target", "target_before"):
                if trial.get(key):
                    view[key] = _compact_physical(trial[key])
            for key, name in (("proofs", "proof"), ("required_reuse", "required_reuse"),
                              ("operand_bindings", "operand_binding"),
                              ("control_overrides", "control_override")):
                if key in trial:
                    view[f"{name}_count"] = len(view.pop(key))
        return view

    return project(result)
