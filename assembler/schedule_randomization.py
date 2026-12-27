"""Seeded scoreboard allocation and timing perturbations of a sm120 MachineFunction."""
from dataclasses import dataclass, replace
from itertools import chain
from random import Random

from .cfg_schedule import MissingWait, claim_req_gaps, fixed_gaps, scoreboard_hazards
from .scheduling_profile import PROFILE


@dataclass(frozen=True)
class ScoreboardSampling:
    """Limit only ordinary colors. Restart the RNG for each protocol binding."""
    seed: int | None
    count: int
    eligible: tuple[int, ...] | None = None

    def __post_init__(self):
        if self.seed is not None and type(self.seed) is not int:
            raise TypeError("scoreboard seed must be an integer")
        if type(self.count) is not int or not 1 <= self.count <= len(PROFILE.boards):
            raise ValueError("scoreboard count must be in 1..6")
        if self.eligible is not None and (
                not self.eligible or any(type(sb) is not int or sb not in PROFILE.boards for sb in self.eligible)
                or len(set(self.eligible)) != len(self.eligible)):
            raise ValueError("scoreboard pool must contain distinct physical IDs in 0..5")

    def pool(self, boards):
        if self.eligible is not None:
            boards = [sb for sb in boards if sb in self.eligible]
        rng = None if self.seed is None else Random(self.seed)
        if rng is not None:
            rng.shuffle(boards)
        return boards[:self.count], rng


def _redistribute(ops, cfg, controls, model, rng, end_groups, entries):
    # Translate the issue time of each non-entry PC by delta[pc]. Moving a
    # single PC adds to its predecessor's stall and subtracts from its own.
    # Block entries stay at zero, so every path from a to b changes in length
    # by delta[b] - delta[a], even across joins and loop backedges.
    floors, caps = [], []
    for op, c in zip(ops, controls, strict=True):
        if PROFILE.fixed_control(op.name) is not None or c.stall == 0:
            floors.append(c.stall)
            caps.append(c.stall)
        else:
            floors.append(op.minimum)
            keep = not c.yield_val and (c.batch_t or op.keep_group_for or not end_groups)
            caps.append(PROFILE.max_wait if keep else PROFILE.max_stall)

    incoming = [{} for _ in controls]
    outgoing = [{} for _ in controls]

    def tighten(probe):
        # For each path enforce delta[a] - delta[b] <= original slack.
        # A cycle ending at its own origin has invariant duration.
        changed = False
        for gap in chain(claim_req_gaps(ops, cfg, probe),
                         scoreboard_hazards(ops, cfg, probe, model),
                         fixed_gaps(ops, cfg, probe, model)):
            if isinstance(gap, MissingWait):
                raise ValueError(gap.describe())
            a, b = gap.path[0], gap.path[-1]
            if a == b:
                continue
            slack = sum(controls[i].stall for i in gap.path[:-1]) - gap.required
            if slack < 0:
                raise ValueError(gap.describe(controls))
            if a not in incoming[b] or slack < incoming[b][a]:
                incoming[b][a] = outgoing[a][b] = slack
                changed = True
        return changed

    # Walking at minimum stalls exposes all relevant intervals on a linear
    # path. At joins it can select a different path from the original. Each
    # retry tightens an integer bound, with the original still feasible.
    tighten([replace(c, stall=m) for c, m in zip(controls, floors, strict=True)])
    while True:
        delta = [0] * len(controls)
        probe = [replace(c) for c in controls]
        # A reverse sweep can move right-packed delay several PCs left;
        # a forward sweep can split it back across intermediate PCs.
        for block in cfg.blocks:
            for order in (reversed(block[1:]), block[1:]):
                for pc in order:
                    if pc in entries:  # MIR also splits at unreferenced labels.
                        continue
                    left, right = probe[pc - 1], probe[pc]
                    low = max(floors[pc - 1] - left.stall, right.stall - caps[pc])
                    high = min(caps[pc - 1] - left.stall, right.stall - floors[pc])
                    for a, slack in incoming[pc].items():
                        low = max(low, delta[a] - slack - delta[pc])
                    for b, slack in outgoing[pc].items():
                        high = min(high, delta[b] + slack - delta[pc])
                    if low != high:
                        move = rng.randint(low, high)
                        left.stall += move
                        right.stall -= move
                        delta[pc] += move
        if cfg.linear or not tighten(probe):
            return probe


def randomize_timing(ops, cfg, controls, model, *, seed, stalls, end_groups, entries):
    rng = Random(seed)
    result = (_redistribute(ops, cfg, controls, model, rng, end_groups, entries)
              if stalls else [replace(c) for c in controls])
    if end_groups:
        for pc in sorted(cfg.reachable):
            c = result[pc]
            if (c.stall and not c.batch_t and not ops[pc].keep_group_for
                    and PROFILE.fixed_control(ops[pc].name) is None):
                c.yield_val = 1 if c.stall > PROFILE.max_wait else rng.randrange(2)
    return result
