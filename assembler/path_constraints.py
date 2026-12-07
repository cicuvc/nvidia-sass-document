"""Learn finite-domain clauses from violated paths of a partially pinned schedule."""
from collections import defaultdict
import os
import sys

from .cfg_schedule import (MissingWait, WaitPlacement, _repair_gap, claim_req_gaps,
                           event_fields, scoreboard_hazards, scoreboard_overflow)
from .scheduling_profile import PROFILE

WAIT_ON = 1 << 1
WAIT_OFF = 1 << 0


class PathClauses:
    """A literal restricts a field to a bit mask of allowed values.

    Start each solve at the last assignment. Branch on a false clause: every
    solution must satisfy at least one of its literals. Narrow that domain and
    revisit only clauses mentioning the changed field. Branch restrictions are
    temporary; learned clauses and the last satisfying assignment persist.
    """
    def __init__(self):
        self.domains = {}
        self.values = {}
        self.clauses = []
        self.reasons = []
        self.users = defaultdict(list)
        self.pending = []

    def variable(self, key, choices, preferred):
        domain = sum(1 << v for v in choices)
        self.domains[key] = domain
        self.values[key] = (1 << preferred) if (1 << preferred) & domain else domain & -domain

    def add(self, literals, reason):
        masks = {}
        for key, mask in literals:
            allowed = mask & self.domains[key]
            if allowed & self.values[key]:
                raise AssertionError('path constraint does not exclude its witness')
            if allowed:
                masks[key] = masks.get(key, 0) | allowed
        if not masks:
            raise ValueError(reason)
        index = len(self.clauses)
        self.clauses.append(tuple(masks.items()))
        self.reasons.append(reason)
        for key in masks:
            self.users[key].append(index)
        self.pending.append(index)

    def solve(self):
        # Merge earlier components when a new path mentions fields from
        # both. A contradiction in one component never backtracks another.
        pending = dict.fromkeys(self.pending)
        self.pending.clear()
        while pending:
            first, _ = pending.popitem()
            work = [first]
            seen = set()
            visited_clauses = set()
            variables = [key for key, _ in self.clauses[first]]
            while variables:
                key = variables.pop()
                if key in seen:
                    continue
                seen.add(key)
                for clause in self.users[key]:
                    if clause in visited_clauses:
                        continue
                    visited_clauses.add(clause)
                    if clause in pending:
                        del pending[clause]
                        work.append(clause)
                    variables.extend(k for k, _ in self.clauses[clause] if k not in seen)
            self._solve_component(work, seen)

    def _solve_component(self, work, keys):
        domains = {key: self.domains[key] for key in keys}
        work.sort(key=lambda index: len(self.clauses[index]), reverse=True)
        trail, stack = [], []
        while True:
            while work:
                index = work.pop()
                clause = self.clauses[index]
                if any(mask & self.values[key] for key, mask in clause):
                    continue
                choices = [(key, mask & domains[key]) for key, mask in clause if mask & domains[key]]
                # Keep the remaining work only at genuine choice points.
                if len(choices) > 1:
                    stack.append((len(trail), work.copy(), iter(choices[1:])))
                if choices:
                    key, allowed = choices[0]
                    break
                while stack:
                    mark, remaining, alternatives = stack[-1]
                    while len(trail) > mark:
                        k, domain, value = trail.pop()
                        domains[k] = domain
                        self.values[k] = value
                    alternative = next(alternatives, None)
                    if alternative:
                        key, allowed = alternative
                        work = remaining.copy()
                        break
                    stack.pop()
                else:
                    raise ValueError(f'no compatible path assignments: {self.reasons[index]}')
                break
            else:
                return
            trail.append((key, domains[key], self.values[key]))
            domains[key] = allowed
            self.values[key] = allowed & -allowed
            work.extend(self.users[key])


def complete_paths(ops, cfg, controls, pins, model, group_boards, ceilings, seed):
    clauses = PathClauses()
    none = PROFILE.none
    claims = ('wr_sb', 'rd_sb')
    boards = tuple(sb for sb in PROFILE.order if sb not in group_boards)
    base = [c.stall for c in controls]
    for i, (op, c, pin) in enumerate(zip(ops, controls, pins)):
        preferred = seed[i] if seed is not None else c
        programmable = op.encodable_claims.intersection(f for f, _ in event_fields(op))
        for field in claims:
            value = getattr(c, field)
            choices = (value,) if field in pin or field not in programmable or value != none else (*boards, none)
            clauses.variable((i, field), choices, getattr(preferred, field))
        for sb in PROFILE.boards:
            value = int(sb in c.req_bits)
            choices = (value,) if value or 'req_bits' in pin else (0, 1)
            clauses.variable((i, sb), choices, int(sb in preferred.req_bits))

    def escape_event(i, field, sb):
        # Earlier fields have precedence over a covering claim. Changing the
        # effective field can also change which predicate wait settles it.
        for f in ops[i].claim_fields(field):
            if getattr(controls[i], f) != none:
                yield (i, f), ~(1 << sb)
                break
            yield (i, f), ~(1 << none)

    def earlier_waits(path, placement, sb):
        for k in reversed(path[1:-1]):
            if not placement.may_settle(k, ops[k], model):
                continue
            if sb not in controls[k].req_bits:
                yield (k, sb), WAIT_ON
            elif placement.word is not None:
                # A wait at a first read that itself reclaims this board
                # does not discharge the later per-word obligation.
                for f in claims:
                    if getattr(controls[k], f) == sb:
                        yield (k, f), ~(1 << sb)
                        break

    def event_cut(h):
        i, j, sb = h.path[0], h.path[-1], h.sb
        if sb != none:
            if isinstance(h, MissingWait):
                placement = h.placement
                if placement.accepts(j, ops[j], model):
                    yield (j, sb), WAIT_ON
                if h.reuse_field:
                    yield (j, h.reuse_field), ~(1 << sb)
            else:
                field = next(f for f in ops[i].claim_fields(h.event) if getattr(controls[i], f) != none)
                users = cfg.exec_users.get(i, ()) if field == 'wr_sb' else ()
                placement = WaitPlacement(exec_users=users)
                yield (j, sb), WAIT_OFF
            yield from earlier_waits(h.path, placement, sb)
        yield from escape_event(i, h.field if isinstance(h, MissingWait) else h.event, sb)

    rounds = cuts = 0
    while True:
        rounds += 1
        for i, c in enumerate(controls):
            for f in claims:
                setattr(c, f, clauses.values[i, f].bit_length() - 1)
            c.req_bits = {sb for sb in PROFILE.boards if clauses.values[i, sb] == WAIT_ON}
            c.stall = base[i]
        for i, c in enumerate(controls):
            if c.wr_sb == c.rd_sb != none and not set(claims) <= ops[i].external_fields:
                reason = f'instruction {i}: simultaneous claims on SB{c.wr_sb}'
                clauses.add([((i, f), ~(1 << c.wr_sb)) for f in claims], reason)

        # Stalls only grow for a fixed assignment. A timing witness rules
        # out SB choices only when even the pinned path ceilings fall short.
        for gap in claim_req_gaps(ops, cfg, controls):
            try:
                _repair_gap(gap, controls, ceilings)
            except ValueError as exc:
                reason = str(exc)
                i, j, sb = gap.path[0], gap.path[-1], gap.sb
                for f in claims:
                    if getattr(controls[i], f) == sb:
                        literals = [((i, f), ~(1 << sb))]
                        if not gap.explicit:
                            literals.insert(0, ((j, sb), WAIT_OFF))
                        clauses.add(literals, reason)

        for i in sorted(cfg.reachable):
            for h in scoreboard_hazards(ops, cfg, controls, model, origin=i):
                if isinstance(h, MissingWait):
                    reason = h.describe()
                else:
                    try:
                        _repair_gap(h, controls, ceilings)
                        continue
                    except ValueError as exc:
                        reason = str(exc)
                clauses.add(event_cut(h), reason)
                # One witness per origin suffices for progress. Other origins
                # can contribute independent clauses in this same round.
                break

        overflow = scoreboard_overflow(ops, controls) if cfg.linear else None
        if overflow:
            j, sb = overflow
            reason = f'SB{sb} capacity exceeded at instruction {j}'
            literals = [((k, sb), WAIT_ON) for k in range(j, -1, -1) if sb not in controls[k].req_bits]
            literals.extend(((k, f), ~(1 << sb)) for k in range(j + 1) for f in claims
                            if getattr(controls[k], f) == sb)
            clauses.add(literals, reason)
        if not clauses.pending:
            repaired = [c.stall for c in controls]
            if repaired != base:
                base = repaired
                continue
            if os.environ.get('SASS_SCHED_TRACE') == '1':
                print(f'sched: path solver rounds={rounds} clauses={cuts}', file=sys.stderr)
            return
        cuts += len(clauses.pending)
        clauses.solve()
