"""Optional, caller-specified scoreboard latency scenarios for the SASS editor.

These estimates do not participate in legality checking. They describe one
issue trace with all claims and waits active, ignoring warp scheduling,
resource contention, and the cost of control transfers beyond encoded stalls.
"""
from __future__ import annotations

from bisect import bisect_right
from fractions import Fraction

from assembler.scheduling_profile import PROFILE

from .editor_groups import UnsupportedStream, ordered_groups
from .editor_latency import Producer, bind_sites, latency, mnemonic, representable, validate_scenarios


def critical_cycle(matrix):
    """Maximum cycle mean of a repeated transfer and one clock attaining it.

    Each row maps input clocks to one output clock. All relevant cycles
    contain at most one vertex per clock and length at most len(matrix).
    A stale completion clock on a never-waited board only adds a zero loop.
    """
    result, critical = Fraction(0), 0
    for start in range(len(matrix)):
        state = {start: 0}
        for length in range(1, len(matrix) + 1):
            state = {j: max(state[i] + row[i] for i in state.keys() & row.keys())
                     for j, row in enumerate(matrix) if not state.keys().isdisjoint(row)}
            if start in state:
                candidate = Fraction(state[start], length)
                if candidate > result:
                    result, critical = candidate, start
    return result, critical


def cycles(value):
    """Keep integral results exact, rounding rational cycles only for JSON."""
    if value.denominator == 1:
        return representable(value.numerator)
    try:
        return float(value)
    except OverflowError:
        raise ValueError("scenario latency too large to represent fractional cycles") from None


def _merge(dst, src, delay=0):
    for i, age in src.items():
        dst[i] = max(dst.get(i, 0), age + delay)


def transfer(trace, table, loop, groups=None):
    # Issue time and latest completion time for each scoreboard are maxima
    # of the input clocks plus offsets. Propagate those symbolic expressions
    # instead of assuming the counters are empty on every loop iteration.
    issue = {0: 0}
    pending = [{sb + 1: 0} if loop else {} for sb in PROFILE.boards]
    if groups:
        trace = groups.steps
        # Only the incoming groups are independent boundary clocks.
        pending.extend({len(PROFILE.boards) + i + 1: 0} if i < len(groups.carry) else {}
                       for i in range(len(groups.labels)))
    missing = set()
    waited = {sb for _, waits, _ in trace for sb in waits} if loop else set()
    if groups:
        waited.update(groups.carry)
    for stall, waits, claims in reversed(trace):
        for sb, producer, field in claims:
            if sb in waited and latency(table, producer, field) is None:
                missing.add(f"{mnemonic(producer)}.{field}")
        waited.update(waits)
    if missing:
        return None, sorted(missing)
    for stall, waits, claims in trace:
        for sb in waits:
            _merge(issue, pending[sb])
            pending[sb].clear()
        for sb, producer, field in claims:
            n = latency(table, producer, field)
            if n is not None:
                _merge(pending[sb], issue, n)
        for j in issue:
            issue[j] += stall
    if groups:
        pending = pending[:len(PROFILE.boards)] + [pending[i] for i in groups.carry]
    return [issue, *pending], []


def _estimate(trace, table, loop, groups=None, *, repetitions=0):
    matrix, missing = transfer(trace, table, loop, groups)
    if missing:
        return {"cycles": None, "missing": missing}
    if not loop:
        return {"cycles": cycles(matrix[0][0])}
    period, _ = critical_cycle(matrix)
    result = {"cycles": cycles(period)}
    if repetitions:
        result["cycles_per_iteration"] = cycles(period / repetitions)
    return result


def issue_trace(rows):
    """Read a concrete issue sequence from verified physical rows."""
    trace, partial = [], {}
    for i, row in enumerate(rows):
        c = row["controls"]
        waits = set()
        for group in row["waits"]:
            if group["drain"]:
                waits.add(group["sb"])
            else:
                partial[i] = group["sb"], group["threshold"]
        claims = [(c[field], Producer.from_row(row), field) for field in ("wr_sb", "rd_sb")
                  if c[field] != PROFILE.none]
        trace.append((c["stall"], waits, claims))
    return trace, partial


def path_report(route, rows, scenarios):
    if "path" not in route:
        return route
    if not scenarios and "scenarios" in route:
        return dict(route, scenarios={})
    path = route["path"]
    loop = route["scope"] == "loop"
    repetitions = len(route.get("pattern", ()))
    trace, partial = issue_trace(rows[pc] for pc in path)
    unsupported = "DRAIN" if any(stall == 0 for stall, _, _ in trace) else None
    groups = None
    if not unsupported:
        try:
            groups = ordered_groups(trace, partial, loop)
        except UnsupportedStream as error:
            unsupported = str(error)
    result = {
        **route,
        "encoded_cycles": sum(stall for stall, _, _ in trace),
        "scenarios": {name: ({"cycles": None, "unsupported": unsupported} if unsupported
                              else _estimate(trace, table, loop, groups, repetitions=repetitions))
                      for name, table in scenarios.items()},
    }
    if groups:
        result["ordered_waits"] = [dict(pc=path[i], **info) for i, info in groups.waits.items()]
        if repetitions:
            for step, item in zip(groups.waits, result["ordered_waits"], strict=True):
                item.update(step=step, phase=bisect_right(route["iteration_starts"], step) - 1)
    return result


def project(report, scenarios):
    """Reprice a checked schedule without modifying any previous diagnostics.

    Scenario costs cannot change the encoded controls, reachability,
    dependency constraints or claim-to-wait paths. Only the remaining
    delay at waits and the path estimates depend on the latency tables.
    """
    rows = report["rows"]
    scenarios = bind_sites(rows, scenarios)

    def remaining(claim, drain):
        producer = Producer.from_row(rows[claim["pc"]])
        values = {}
        for name, table in scenarios.items():
            n = latency(table, producer, claim["field"])
            values[name] = None if n is None or not drain else max(0, n - claim["elapsed"])
        return dict(claim, remaining=values)

    def wait(group):
        return dict(group, claims=[remaining(c, group["drain"]) for c in group["claims"]])

    return dict(report,
                rows=[dict(row, waits=[wait(g) for g in row["waits"]]) if row["waits"] else row
                      for row in rows],
                paths=[path_report(p, rows, scenarios) for p in report["paths"]])
