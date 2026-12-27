"""Integer issue-time difference constraints for a fixed instruction order."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Gap:
    before: int
    after: int
    cycles: int
    reason: str = ''


class StallCapacityError(ValueError):
    """The given instruction path cannot carry all required stall cycles."""
    def __init__(self, message, path, deficit, reason):
        super().__init__(message)
        self.path = tuple(path)
        self.deficit = deficit
        self.reason = reason


def solve_stalls(minima, constraints, *, maximum=15, ceilings=None, pc_base=0):
    """Minimize total stalls with T[after] - T[before] >= cycles.

    Visit intervals by right endpoint and add missing cycles as far right as
    capacity permits. Moving any earlier discretionary cycle to that position
    can only improve coverage of the remaining intervals ending there or later.
    """
    stalls = list(minima)
    limits = [maximum] * len(stalls) if ceilings is None else ceilings
    if any(not isinstance(s, int) or not isinstance(cap, int) or not (0 if cap == 0 else 1) <= s <= cap <= maximum
           for s, cap in zip(stalls, limits, strict=True)):
        raise ValueError(f'invalid stall minima or ceilings for maximum {maximum}')
    minimum = min(stalls, default=1)
    for edge in sorted(constraints, key=lambda e: e.after):
        i, j = edge.before, edge.after
        if not 0 <= i < j < len(stalls) or not isinstance(edge.cycles, int) or edge.cycles < 0:
            raise ValueError(f'invalid issue-time constraint {edge}')
        if edge.cycles <= minimum * (j - i):
            continue
        deficit = edge.cycles - sum(stalls[i:j])
        for k in range(j - 1, i - 1, -1):
            if deficit <= 0:
                break
            added = min(limits[k] - stalls[k], deficit)
            stalls[k] += added
            deficit -= added
        if deficit > 0:
            raise StallCapacityError(
                f'instructions {pc_base+i} -> {pc_base+j} {edge.reason} requires {edge.cycles} cycles, '
                f'only {sum(limits[i:j])} encodable. Add an intervening instruction or NOP',
                range(pc_base+i, pc_base+j+1), deficit, edge.reason)
    return stalls
