"""Optional, caller-specified scoreboard latency scenarios for the SASS editor.

These estimates do not participate in legality checking. They describe one
issue trace with all claims and waits active, ignoring warp scheduling,
resource contention, and the cost of control transfers beyond encoded stalls.
"""
from __future__ import annotations

from fractions import Fraction
import re

from assembler.scheduling_profile import PROFILE

from .editor_groups import UnsupportedStream, ordered_groups


def validate_scenarios(scenarios):
    if not isinstance(scenarios, dict):
        raise ValueError("scenarios must map names to latency tables")
    for name, table in scenarios.items():
        if not isinstance(name, str) or not name or not isinstance(table, dict):
            raise ValueError("each scenario needs a name and a latency table")
        for key, n in table.items():
            if (not isinstance(key, str)
                    or not re.fullmatch(r"(?:\*|[A-Z][A-Z0-9_]*)(?:\.(?:rd|wr)_sb)?", key)):
                raise ValueError(f"invalid event {key!r} in scenario {name}")
            if type(n) is not int or n < 0:
                raise ValueError(f"{name}.{key} needs a nonnegative integer latency")


def latency(table, mnemonic, field):
    default = table.get(f"*.{field}", table.get("*"))
    if field == "wr_sb":
        default = table.get(mnemonic, default)
    return table.get(f"{mnemonic}.{field}", default)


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
        return value.numerator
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
        for sb, mnemonic, field in claims:
            if sb in waited and latency(table, mnemonic, field) is None:
                missing.add(f"{mnemonic}.{field}")
        waited.update(waits)
    if missing:
        return None, sorted(missing)
    for stall, waits, claims in trace:
        for sb in waits:
            _merge(issue, pending[sb])
            pending[sb].clear()
        for sb, mnemonic, field in claims:
            n = latency(table, mnemonic, field)
            if n is not None:
                _merge(pending[sb], issue, n)
        for j in issue:
            issue[j] += stall
    if groups:
        pending = pending[:len(PROFILE.boards)] + [pending[i] for i in groups.carry]
    return [issue, *pending], []


def _estimate(trace, table, loop, groups=None):
    matrix, missing = transfer(trace, table, loop, groups)
    if missing:
        return {"cycles": None, "missing": missing}
    return {"cycles": cycles(critical_cycle(matrix)[0]) if loop else matrix[0][0]}


def path_report(path, ops, controls, scenarios, *, loop):
    trace, partial = [], {}
    unsupported = None
    for pc in path:
        op, c = ops[pc], controls[pc]
        waits = c.req_bits | op.depbar_drains
        if op.group_wait is not None and op.group_wait not in waits:
            partial[len(trace)] = op.group_wait, op.threshold
        if c.stall == 0:
            unsupported = "DRAIN"
        claims = [(getattr(c, field), op.name, field) for field in ("wr_sb", "rd_sb")
                  if getattr(c, field) != PROFILE.none]
        trace.append((c.stall, waits, claims))
    groups = None
    if not unsupported:
        try:
            groups = ordered_groups(trace, partial, loop)
        except UnsupportedStream as error:
            unsupported = str(error)
    result = {
        "scope": "loop" if loop else "linear",
        "path": list(path),
        "encoded_cycles": sum(stall for stall, _, _ in trace),
        "scenarios": {name: ({"cycles": None, "unsupported": unsupported} if unsupported
                              else _estimate(trace, table, loop, groups))
                      for name, table in scenarios.items()},
    }
    if groups:
        result["ordered_waits"] = [dict(pc=path[i], **info) for i, info in groups.waits.items()]
    return result
