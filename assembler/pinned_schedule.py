"""Complete hard control-field assignments using the scheduler's path constraints."""
import os
import sys
import time
from dataclasses import replace

from .cfg_schedule import (MissingWait, can_wait, claim_req_gaps, async_groups, group_domains,
                           validate_claims, fixed_gaps, _repair_gap, scoreboard_hazards,
                           scoreboard_overflow)
from .operand import Sched
from .scheduling_profile import PROFILE


_SB_VALUES = (*PROFILE.boards, PROFILE.none)
_NUMERIC_FIELDS = {'wr_sb': _SB_VALUES, 'rd_sb': _SB_VALUES, 'stall': range(0, PROFILE.max_stall + 1),
                   'yield_val': (0, 1), 'batch_t': (0,)}


def parse_pins(bracket, pc, *, allow_batch=False):
    if not bracket:
        return {}
    fields = [v.strip() for v in bracket[1:-1].split(':')]
    names = ('wr_sb', 'rd_sb', 'req_bits', 'stall', 'yield_val', 'batch_t')
    if len(fields) not in (5, 6):
        raise ValueError(f'instruction {pc}: expected [wr:rd:{{req}}:stall:yield] with ? for holes')
    pins = {}
    for name, value in zip(names, fields):
        if value == '?':
            continue
        try:
            if name == 'req_bits':
                if not (value.startswith('{') and value.endswith('}')):
                    raise ValueError
                members = value[1:-1].strip()
                bits = {int(b.strip(), 0) for b in members.split(',')} if members else set()
                if not bits <= set(PROFILE.boards):
                    raise ValueError
                pins[name] = bits
            else:
                number = int(value, 0)
                domain = range(8) if name == 'batch_t' and allow_batch else _NUMERIC_FIELDS[name]
                if number not in domain:
                    raise ValueError
                pins[name] = number
        except ValueError:
            raise ValueError(f'instruction {pc}: invalid pinned {name}={value}') from None
    return pins


def complete_claims(ops, cfg, controls, pins, model, group_boards, ceilings, *, batch_claims):
    """Search only decisions needed by an actual counterexample from the verifier.

    Each decision fills a claim or adds a wait bit. At a dead end undo it
    and try another SB or another wait carrier on that path. Use an explicit
    stack so program length does not limit the number of decisions.
    """
    base = [c.stall for c in controls]
    trace = os.environ.get("SASS_SCHED_TRACE") == "1"
    decisions = edits = backtracks = 0
    last_trace = time.monotonic()
    last_reason = ""

    def trace_state(depth):
        nonlocal last_trace
        if not trace or time.monotonic() - last_trace < 5:
            return
        last_trace = time.monotonic()
        print(f"sched: decisions={decisions} edits={edits} backtracks={backtracks} "
              f"depth={depth} reason={last_reason[:160]}", file=sys.stderr, flush=True)

    reserved = set()
    for p in pins:
        reserved.update(p.get('req_bits', ()))
        reserved.update((p.get('wr_sb', PROFILE.none), p.get('rd_sb', PROFILE.none)))

    recolored = object()

    def next_decision():
        nonlocal decisions, edits, last_reason
        decisions += 1
        for c, stall in zip(controls, base):
            c.stall = stall
        for gap in claim_req_gaps(ops, cfg, controls):
            try:
                _repair_gap(gap, controls, ceilings)
            except ValueError as exc:
                return iter(()), str(exc)
        if cfg.linear:
            overflow = scoreboard_overflow(ops, controls)
            if overflow:
                pc, sb = overflow
                # Drain on or before the claim which exceeds capacity.
                options = ((j, 'req_bits', sb) for j in range(pc, -1, -1)
                           if 'req_bits' not in pins[j] and sb not in controls[j].req_bits
                           and can_wait(ops[j], model)
                           and (not ops[j].guarded or sb in (controls[j].rd_sb, controls[j].wr_sb)))
                return options, f'instruction {pc}: SB{sb} capacity exceeded'

        # Choose the most constrained decision first. In particular, a locked
        # consumer mask can determine a producer's SB across several CFG arms.
        best = None
        domains = {}
        reasons = {}
        preferred = {}
        while True:
            increased = False
            wait_edits = []
            for h in scoreboard_hazards(ops, cfg, controls, model):
                if not isinstance(h, MissingWait):
                    try:
                        _repair_gap(h, controls, ceilings)
                        increased = True
                    except ValueError as exc:
                        # An earlier unconditional wait can end this SB lifetime.
                        carriers = [(k, 'req_bits', h.sb) for k in reversed(h.path[1:-1])
                                    if not ops[k].guarded and can_wait(ops[k], model)
                                    and 'req_bits' not in pins[k] and h.sb not in controls[k].req_bits]
                        return iter(carriers), str(exc)
                    continue
                i, j = h.path[0], h.path[-1]
                if h.sb != PROFILE.none:
                    options = [(k, 'req_bits', h.sb) for k in h.carriers(ops, controls, model, h.sb)
                               if 'req_bits' not in pins[k] and h.sb not in controls[k].req_bits]
                    if not options:
                        return iter(()), h.describe()
                    if not batch_claims:
                        return iter(options), h.describe()
                    if options[0] not in wait_edits:
                        wait_edits.append(options[0])
                    increased = True
                    continue
                fields = [f for f in ops[i].claim_fields(h.field) if f not in pins[i]]
                if not fields:
                    return iter(()), h.describe()
                available = set(PROFILE.boards) - {controls[i].wr_sb, controls[i].rd_sb} - group_boards
                possibilities = {}
                for field in fields:
                    candidate = h
                    if field != h.field:
                        users = cfg.exec_users.get(i, frozenset()) if field == 'wr_sb' else frozenset()
                        candidate = replace(h, placement=replace(h.placement, exec_users=users))
                    carriers = list(candidate.carriers(ops, controls, model, h.sb))
                    choices = available & domains.get((i, field), available)
                    if all('req_bits' in pins[k] for k in carriers):
                        allowed = set().union(*(controls[k].req_bits for k in carriers))
                        for k in h.path[1:-1]:
                            allowed.update(ops[k].depbar_drains)
                        choices &= allowed
                    if choices:
                        possibilities[field] = choices
                if not possibilities:
                    return iter(()), f'{h.describe()} conflicts with pinned controls'
                if len(possibilities) > 1 and not batch_claims:
                    options = [(i, f, sb) for f, choices in possibilities.items()
                               for sb in PROFILE.order if sb in choices]
                    return iter(options), h.describe()
                field, choices = next(iter(possibilities.items()))
                key = i, field
                domains[key] = choices
                preferred.setdefault(key, set())
                preferred[key].update(controls[j].req_bits)
                reasons[key] = h.describe()
            if wait_edits:
                for j, _, sb in wait_edits:
                    controls[j].req_bits.add(sb)
                edits += len(wait_edits)
                last_reason = f'batched {len(wait_edits)} waits'
                for gap in claim_req_gaps(ops, cfg, controls):
                    try:
                        _repair_gap(gap, controls, ceilings)
                    except ValueError as exc:
                        return iter(()), str(exc)
            if not increased:
                break
        if batch_claims and domains:
            # An unassigned claim has no per-word first-access checks yet.
            # Test the actual color against hard masks on every reachable arm.
            # Giving holes every wait bit asks whether a carrier can exist;
            # the next pass places only the waits the chosen colors need.
            all_boards = frozenset(PROFILE.boards)
            possible = [replace(c, req_bits=c.req_bits if 'req_bits' in p else all_boards)
                        for c, p in zip(controls, pins, strict=True)]
        for key in sorted(domains, key=lambda k: len(domains[k])):
            choices = domains[key]
            i, field = key
            slots = sorted(choices, key=lambda b: (b not in preferred[key], b in reserved, PROFILE.order.index(b)))
            if batch_claims:
                c = controls[i]
                other = c.rd_sb if field == 'wr_sb' else c.wr_sb
                for sb in slots:
                    if sb == other:
                        continue
                    setattr(possible[i], field, sb)
                    hazards = scoreboard_hazards(ops, cfg, possible, model,
                                                 origin=i, claim_field=field)
                    if not any(isinstance(h, MissingWait) for h in hazards):
                        break
                else:
                    return iter(()), reasons[key]
                setattr(c, field, sb)
                edits += 1
                continue
            options = [(i, field, sb) for sb in slots]
            if best is None or len(options) < len(best[0]):
                best = options, reasons[key]
        if batch_claims and domains:
            last_reason = f'colored {len(domains)} claims'
            return recolored
        if best:
            last_reason = best[1]
            return iter(best[0]), best[1]
        return None

    stack = []
    while True:
        decision = next_decision()
        if decision is recolored:
            trace_state(len(stack))
            continue
        if decision is None:
            trace_state(len(stack))
            return
        options, reason = decision
        if batch_claims:
            raise ValueError(reason)
        while True:
            edit = next(options, None)
            if edit is not None:
                j, field, sb = edit
                if field == 'req_bits':
                    controls[j].req_bits.add(sb)
                else:
                    setattr(controls[j], field, sb)
                edits += 1
                stack.append((options, edit))
                trace_state(len(stack))
                break
            if not stack:
                raise ValueError(f'cannot complete pinned controls: {reason}')
            options, (j, field, sb) = stack.pop()
            backtracks += 1
            if field == 'req_bits':
                controls[j].req_bits.remove(sb)
            else:
                setattr(controls[j], field, PROFILE.none)
            trace_state(len(stack))


def schedule_pinned(ops, cfg, pins, model, *, batch_claims=False):
    controls, ceilings = [], []
    for i, (op, p) in enumerate(zip(ops, pins, strict=True)):
        c = Sched(**p)
        c.stall = p.get('stall', op.minimum)
        ceiling = min(p.get('stall', PROFILE.max_stall), PROFILE.max_wait if p.get('yield_val') == 0 else PROFILE.max_stall)
        fixed = PROFILE.fixed_control(op.name)
        if fixed is not None and (c.stall, c.yield_val) != fixed:
            raise ValueError(f'instruction {i} {op.name}: fixed control requires '
                             f'stall={fixed[0]} yield={fixed[1]}')
        if fixed is None and not op.minimum <= c.stall <= ceiling:
            raise ValueError(f'instruction {i} {op.name}: pinned timing conflicts with '
                             f'minimum {op.minimum} or encoding limit {ceiling}')
        validate_claims(i, op, c, pinned=True)
        controls.append(c)
        ceilings.append(ceiling)

    while True:
        gaps = list(fixed_gaps(ops, cfg, controls, model))
        if not gaps:
            break
        for gap in gaps:
            _repair_gap(gap, controls, ceilings)

    last_error = ValueError('no distinct scoreboards available for async groups')
    for allocation in group_domains(ops, cfg, pins):
        # A domain choice also affects allocation of ordinary register events.
        trial = [replace(c, req_bits=c.req_bits.copy()) for c in controls]
        try:
            group_boards = async_groups(ops, cfg, trial, allocation=allocation)
            complete_claims(ops, cfg, trial, pins, model, group_boards, ceilings, batch_claims=batch_claims)
        except ValueError as exc:
            last_error = exc
            continue
        for op, p, c in zip(ops, pins, trial, strict=True):
            fixed = PROFILE.fixed_control(op.name)
            if fixed is not None:
                c.stall, c.yield_val = fixed
            else:
                c.yield_val = p.get('yield_val', PROFILE.yield_for(c.stall))
        return trial
    raise last_error
