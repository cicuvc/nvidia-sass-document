"""Integer issue-time difference constraints for a fixed instruction order."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Gap:
    before: int
    after: int
    cycles: int
    reason: str = ''


def solve_stalls(minima, constraints, *, maximum=15):
    """Minimize total stalls with T[after] - T[before] >= cycles.

    Visit intervals by right endpoint and add missing cycles as far right as
    capacity permits. Moving any earlier discretionary cycle to that position
    can only improve coverage of the remaining intervals ending there or later.
    """
    stalls = list(minima)
    if any(not isinstance(s, int) or not 1 <= s <= maximum for s in stalls):
        raise ValueError(f'stall minima must be integers in [1, {maximum}]')
    for edge in sorted(constraints, key=lambda e: e.after):
        i, j = edge.before, edge.after
        if not 0 <= i < j < len(stalls) or not isinstance(edge.cycles, int) or edge.cycles < 0:
            raise ValueError(f'invalid issue-time constraint {edge}')
        if edge.cycles <= j - i:
            continue
        deficit = edge.cycles - sum(stalls[i:j])
        for k in range(j - 1, i - 1, -1):
            if deficit <= 0:
                break
            added = min(maximum - stalls[k], deficit)
            stalls[k] += added
            deficit -= added
        if deficit > 0:
            raise ValueError(f'instructions {i} -> {j} {edge.reason} requires {edge.cycles} cycles, '
                             f'only {(j-i)*maximum} encodable. Add an intervening instruction or NOP')
    return stalls
