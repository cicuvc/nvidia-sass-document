"""Explain the assembler's verified physical control codes using its own CFG."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, replace
from itertools import chain

from assembler.cfg_schedule import (
    MissingWait, claim_req_gaps, event_fields, fixed_gaps, scoreboard_hazards, walk_after,
)
from assembler.sass_schedule import machine_controls
from assembler.scheduling_profile import PROFILE

from .allocation_banks import evaluate_banks
from .editor_scenarios import latency, path_report, validate_scenarios


def _words(accesses):
    prefix = {"GPR": "R", "UGPR": "UR", "PRED": "P", "UPRED": "UP"}
    return [f"{prefix.get(file, file)}{n}" for file, n in sorted(accesses)]


def _reuse(rows, machine):
    """Show which operand is marked, could be requested, or was rejected."""
    def reference(pc):
        if pc is not None:
            return {k: rows[pc][k] for k in ("id", "part", "pc")}

    plan = machine.plan_reuse(add=False)
    for mark in plan.preserved:
        required = (mark.producer, mark.slot) in machine.required_reuse
        rows[mark.producer]["reuse_info"][mark.slot] = {
            "kind": "required" if required else "marked",
            "words": _words(mark.registers), "consumer": reference(mark.consumer)}
    for decision in plan.rejected:
        if decision.code == "disabled":
            item = {"kind": "candidate", "consumer": reference(decision.consumer)}
        else:
            item = {"kind": "rejected", "code": decision.code, "detail": decision.detail,
                    "at": reference(decision.consumer)}
        rows[decision.producer]["reuse_info"][decision.slot] = item
    return plan


def _limits(rows, ops, cfg, controls, model):
    # The verifier returns strictly short paths. Scaling *all* lengths by
    # 1/2 preserves the shortest paths (including loop-carried dependences)
    # and exposes tight edges. Only report equality at the original lengths.
    probe = [replace(c, stall=c.stall / 2) for c in controls]
    tight = set()
    for gap in chain(claim_req_gaps(ops, cfg, probe),
                     scoreboard_hazards(ops, cfg, probe, model),
                     fixed_gaps(ops, cfg, probe, model)):
        if isinstance(gap, MissingWait):
            raise ValueError(gap.describe())
        if gap.required > 1 and sum(controls[j].stall for j in gap.path[:-1]) == gap.required:
            tight.add(gap)
    for gap in sorted(tight, key=lambda g: (g.path, g.reason)):
        stall = controls[gap.path[-2]].stall
        rows[gap.path[-1]]["limits"].append({
            "producer": rows[gap.path[0]]["id"], "path": list(gap.path), "rule": gap.reason,
            "required": gap.required, "covered_before_last_issue": gap.required - stall,
            "extra_slots": max(0, stall - 1),
        })


def _waits(rows, ops, cfg, controls, scenarios):
    # Union at joins. A guarded ordinary wait need not empty the counter
    # for all paths. The verifier separately checks per-word placement.
    groups = []
    for op, control in zip(ops, controls, strict=True):
        boards = set(control.req_bits) | op.depbar_drains
        if op.group_wait is not None:
            boards.add(op.group_wait)
        groups.append({sb: {"sb": sb, "claims": [], "drain": sb in control.req_bits or
                           sb in op.depbar_drains} for sb in sorted(boards)})
        if op.group_wait is not None:
            groups[-1][op.group_wait]["threshold"] = op.threshold
    for i in sorted(cfg.reachable):
        events = dict(event_fields(ops[i]))
        for field in ("wr_sb", "rd_sb"):
            board = getattr(controls[i], field)
            if board == PROFILE.none:
                continue
            covered = [event for event in events if event == field or (
                field in ops[i].claim_fields(event) and getattr(controls[i], event) == PROFILE.none)]
            words = set().union(*(events[event] for event in covered))

            def drained(j):
                return (board in ops[j].depbar_drains or
                        (board in controls[j].req_bits and not ops[j].guarded))

            for j, elapsed, _ in walk_after(i, cfg, controls, drained):
                if board not in groups[j]:
                    continue
                group = groups[j][board]
                conflicts = words & ops[j].writes.keys()
                if "wr_sb" in covered:
                    conflicts.update(events["wr_sb"].keys() & ops[j].reads.keys())
                remaining = {}
                for name, table in scenarios.items():
                    n = latency(table, ops[i].name, field)
                    remaining[name] = None if n is None or not group["drain"] else max(0, n - elapsed)
                group["claims"].append({
                    "producer": rows[i]["id"], "pc": i, "field": field,
                    "events": covered, "words": _words(words), "conflicts": _words(conflicts),
                    "elapsed": elapsed, "remaining": remaining,
                })
    for row, waits in zip(rows, groups, strict=True):
        row["waits"] = list(waits.values())


def _single_path_loop(cfg, head, tail):
    # Model one taken backedge only if the path to it needs no choices
    # within the interval. Never add the costs of mutually exclusive arms.
    path = [head]
    while path[-1] != tail:
        inside = [x for x in cfg.successors[path[-1]] if head <= x <= tail]
        if len(inside) != 1 or inside[0] <= path[-1]:
            return None
        path.append(inside[0])
    return path


def _paths(ops, cfg, controls, scenarios):
    if cfg.linear:
        return [path_report(sorted(cfg.reachable), ops, controls, scenarios, loop=False)]
    result = []
    for tail in sorted(cfg.reachable):
        for head in cfg.successors[tail]:
            if head > tail:
                continue
            path = _single_path_loop(cfg, head, tail)
            if path:
                result.append(path_report(path, ops, controls, scenarios, loop=True))
            else:
                result.append({"scope": "loop", "backedge": [tail, head],
                               "unsupported": "multiple paths or nested backedges"})
    return result


def explain(machine, ids, scenarios=None, *, latency_profile=None, coalesced_words=None):
    """Return a JSON-ready schedule report. IDs may repeat for expanded templates."""
    if scenarios is None:
        scenarios = {}
    validate_scenarios(scenarios)
    rows = []
    parts = Counter()
    removed = coalesced_words or {}
    for inst, site in zip(machine.instructions, ids, strict=True):
        c = inst.complete_controls()
        while parts[site] in removed.get(site, ()):
            parts[site] += 1
        rows.append({
            "pc": inst.id, "id": site, "part": parts[site], "opcode": inst.opcode,
            "controls": dict(vars(c), req_bits=sorted(c.req_bits)),
            "reuse": list(inst.reuse_slots), "reuse_info": {},
            "reads": _words(inst.reads), "writes": _words(inst.writes),
            "block": None, "issue": None, "distance": None, "idle_before": None,
            "limits": [],
        })
        parts[site] += 1
    result = {"scope": "kernel", "rows": rows}

    def inspect(ops, cfg, controls, model):
        # Use the verifier's retiming hook with the identity transform.
        # This keeps execution guards, opcode exceptions, and call/CFG
        # policies in sync with the verifier.
        result["blocks"] = []
        incoming = {block.start: [] for block in cfg.blocks}
        for pc in sorted(cfg.reachable):
            for successor in cfg.successors[pc]:
                if successor in incoming:
                    incoming[successor].append({"pc": pc, "id": rows[pc]["id"],
                                                "distance": controls[pc].stall})
        for block in cfg.blocks:
            time = 0
            for pc in block:
                fixed = PROFILE.fixed_control(ops[pc].name)
                rows[pc].update(block=block.start, issue=time,
                                minimum_stall=fixed[0] if fixed else ops[pc].minimum)
                if pc != block.start:
                    gap = controls[pc - 1].stall
                    rows[pc].update(distance=gap, idle_before=max(0, gap - 1))
                time += controls[pc].stall
            result["blocks"].append({"start": block.start, "stop": block.stop,
                                     "incoming": incoming[block.start], "encoded_cycles": time})
        result["static_stall_sum"] = sum(c.stall for i, c in enumerate(controls) if i in cfg.reachable)
        result["paths"] = _paths(ops, cfg, controls, scenarios)
        _limits(rows, ops, cfg, controls, model)
        _waits(rows, ops, cfg, controls, scenarios)
        return controls

    machine_controls(machine, synthesize=False, indirect_policy="require",
                     latency_profile=latency_profile, retime=inspect)
    banks = evaluate_banks(machine, reuse_plan=_reuse(rows, machine))
    result["banks"] = {k: v for k, v in vars(banks).items() if k != "instructions"}
    result["reuse_marks"] = sum(len(row["reuse"]) for row in rows)
    for row, demand in zip(rows, banks.instructions, strict=True):
        row["banks"] = asdict(demand)
    return result
