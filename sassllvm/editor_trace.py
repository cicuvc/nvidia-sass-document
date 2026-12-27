"""Explain issue times under an explicit scoreboard-latency scenario."""
from __future__ import annotations

from collections import defaultdict

from assembler.scheduling_profile import PROFILE

from .editor_edits import EditError
from .editor_scenarios import critical_cycle, cycles, latency, transfer


def _boundary(matrix):
    """A periodic solution, normalized to the start of a loop iteration.

    Subtract one period per edge. Every closed walk now has nonpositive
    weight. Longest distances from a clock on a zero-weight cycle give a
    fixed point, attained by simple paths of at most N-1 edges. Starting
    at the issue clock would miss a recurrence through a carried wait.
    """
    period, critical = critical_cycle(matrix)
    distances = {critical: 0}
    for _ in range(len(matrix) - 1):
        previous = distances.copy()
        for j, row in enumerate(matrix):
            for i in previous.keys() & row.keys():
                candidate = previous[i] + row[i] - period
                if j not in distances or candidate > distances[j]:
                    distances[j] = candidate
        if distances == previous:
            break
    return period, {j - 1: n - distances[0] for j, n in distances.items() if j}


def _issues(trace, table, loop):
    """Yield (arrival, issue, drained events) in trace order.

    The boundary solution gives completion times, but not the responsible
    producers. Replaying one preceding iteration recovers every reaching
    event. A board waited in this iteration was also drained in that one.
    """
    pending = defaultdict(list)
    if loop:
        matrix, missing = transfer(trace, table, True)
        if missing:
            raise EditError(f"missing latencies for {missing}")
        period, initial = _boundary(matrix)
        for sb, due in initial.items():
            pending[sb].append((due - period, None))
        arrival = -period
    else:
        arrival = 0
    for iteration in ((-1, 0) if loop else (0,)):
        for index, (stall, waits, claims) in enumerate(trace):
            events = [event for sb in sorted(waits) for event in pending.pop(sb, ())]
            issue = max([arrival, *(due for due, _ in events)])
            if iteration == 0:
                yield arrival, issue, events
            for sb, mnemonic, field in claims:
                duration = latency(table, mnemonic, field)
                if duration is not None:
                    source = (sb, index, iteration, issue, duration, field)
                    pending[sb].append((issue + duration, source))
            arrival = issue + stall
        if loop and arrival != (iteration + 1) * period:
            raise EditError("inconsistent periodic scoreboard clocks")


def _step(row):
    controls = row["controls"]
    waits = {group["sb"] for group in row["waits"] if group["drain"]}
    claims = [(controls[field], row["mnemonic"], field) for field in ("wr_sb", "rd_sb")
              if controls[field] != PROFILE.none]
    return controls["stall"], waits, claims


def timeline(report, path, scenario, table):
    """Explain the same trace the path-based ranking used to score a trial."""
    route = report["paths"][path]
    estimate = route.get("scenarios", {}).get(scenario, {})
    duration = estimate.get("cycles")
    if duration is None:
        reason = route.get("unsupported") or estimate.get("unsupported") or estimate.get("missing")
        raise EditError(f"path {path} has no cycle estimate for {scenario!r} ({reason})")
    rows = [report["rows"][pc] for pc in route["path"]]
    trace = [_step(r) for r in rows]
    loop = route["scope"] == "loop"
    previous = trace[-1][0] if loop and trace else None
    output, total, delayed = [], 0, 0
    for row, (arrival, issue, events) in zip(rows, _issues(trace, table, loop), strict=True):
        wait = issue - arrival
        total += wait
        delayed += int(wait > 0)
        distance = None if previous is None else cycles(previous + wait)
        previous = row["controls"]["stall"]
        claims = []
        for due, source in events:
            sb, index, iteration, start, latency_cycles, field = source
            producer = rows[index]
            claims.append({
                "producer": producer["id"], "pc": producer["pc"], "part": producer["part"],
                "iteration": iteration, "sb": sb, "field": field, "latency": latency_cycles,
                "issued": cycles(start), "due": cycles(due), "elapsed": cycles(arrival - start),
                "remaining": cycles(max(0, due - arrival)), "limiting": issue > arrival and issue == due,
            })
        output.append({
            "id": row["id"], "pc": row["pc"], "part": row["part"], "opcode": row["opcode"],
            "arrival": cycles(arrival), "issue": cycles(issue), "distance": distance,
            "wait_cycles": cycles(wait), "stall": previous, "claims": claims,
        })
    encoded = route["encoded_cycles"]
    if cycles(encoded + total) != duration:
        raise EditError("issue timeline and path estimate disagree")
    result = {k: v for k, v in route.items() if k not in ("path", "scenarios")}
    result.update(path=path, scenario=scenario, cycles=duration, wait_cycles=cycles(total),
                  delayed_issues=delayed, rows=output)
    return result
