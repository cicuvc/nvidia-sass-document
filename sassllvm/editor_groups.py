"""Resolve ordered LDGDEPBAR groups for an individual scoreboard trace.

An immediate DEPBAR.LE can acknowledge only the older groups on its
stream. Use one logical completion clock per unacknowledged group. Other
scoreboards retain their ordinary one-clock maximum. These extra clocks
are private to the estimator and never appear in the machine controls.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from assembler.scheduling_profile import PROFILE

from .editor_latency import mnemonic


class UnsupportedStream(ValueError):
    pass


@dataclass
class Groups:
    steps: list
    # Logical clock -> (physical board, index of commit, relative iteration).
    labels: dict[int, tuple[int, int, int]]
    # End-of-iteration clock names in next iteration's initial queue order.
    carry: tuple[int, ...]
    waits: dict[int, dict]
    deferred: dict[int, tuple[int, ...]]


def _prior_count(board, trace, partial):
    """Number of unacknowledged commits entering a repeated route.

    Ignoring elapsed time, a whole iteration adds a fixed number of
    commits and caps the queue at each wait. Its count update has form
    min(x + commits, cap). Starting above all thresholds saturates the
    first cap and gives the fixed point in one pass.
    """
    size = max(n for sb, n in partial.values() if sb == board)
    for i, (_, waits, claims) in enumerate(trace):
        if board in waits:
            size = 0
        elif i in partial and partial[i][0] == board:
            size = min(size, partial[i][1])
        size += sum(sb == board for sb, _, _ in claims)
    return size


def ordered_groups(trace, partial, loop):
    """Replace ordered threshold waits with full waits on logical clocks.

    partial maps trace indices to (physical SB, immediate threshold). Inputs
    must describe one concrete path, with any stronger full waits retained.
    """
    if not partial:
        return None
    if any(n is None for _, n in partial.values()):
        raise UnsupportedStream("dynamic threshold wait")
    boards = sorted({sb for sb, _ in partial.values()})
    commits = {sb: [] for sb in boards}
    for i, (_, _, claims) in enumerate(trace):
        for sb, op, field in claims:
            if sb in commits:
                if (mnemonic(op), field) != ("LDGDEPBAR", "wr_sb"):
                    raise UnsupportedStream(f"threshold wait on SB{sb} with {mnemonic(op)}.{field}")
                commits[sb].append(i)

    queues = {sb: deque() for sb in boards}
    labels = {}

    def append(board, index, iteration):
        clock = len(PROFILE.boards) + len(labels)
        labels[clock] = board, index, iteration
        queues[board].append(clock)
        return clock

    if loop:
        # The pending suffix may reach back more than one iteration.
        for board, sites in commits.items():
            if sites:
                for n in range(-_prior_count(board, trace, partial), 0):
                    iteration, slot = divmod(n, len(sites))
                    append(board, sites[slot], iteration)

    initial = len(labels)
    steps, descriptions, deferred = [], {}, {}
    for i, (stall, waits, claims) in enumerate(trace):
        drain = set(waits) - queues.keys()
        for sb in waits & queues.keys():
            drain.update(queues[sb])
            queues[sb].clear()
        if i in partial:
            sb, threshold = partial[i]
            queue = queues[sb]
            retire = max(0, len(queue) - threshold)
            for _ in range(retire):
                drain.add(queue.popleft())
            descriptions[i] = dict(sb=sb, threshold=threshold, retired=retire, retained=len(queue))
            deferred[i] = tuple(queue)
        writes = [(append(sb, i, 0) if sb in queues else sb, name, field)
                  for sb, name, field in claims]
        steps.append((stall, drain, writes))
    carry = tuple(clock for queue in queues.values() for clock in queue) if loop else ()
    if len(carry) != initial:
        raise UnsupportedStream("inconsistent ordered scoreboard boundary")
    return Groups(steps, labels, carry, descriptions, deferred)
