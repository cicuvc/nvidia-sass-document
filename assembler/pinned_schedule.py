"""Complete hard control-field assignments using the scheduler's path constraints."""
import os
import sys
import time
from dataclasses import replace
from itertools import chain

from .cfg_schedule import (MissingWait, can_wait, claim_req_gaps, constant_load_waits, copy_protocol,
                           event_fields, fixed_gaps, _repair_gap, opaque_scoreboard, scoreboard_hazards,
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


def complete_claims(ops, cfg, controls, pins, model, copy_sb, ceilings, *, batch_claims):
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

    def waits(path, sb, register=None, guard_wait_pc=None):
        for j in reversed(path[1:]):
            if j != path[-1] and ops[j].guarded and j != guard_wait_pc:
                continue
            # A constant-load obligation can also end at an earlier genuine
            # read of that word which waits without reclaiming the same slot.
            if register is not None and j != path[-1]:
                if register not in ops[j].reads or sb in (controls[j].wr_sb, controls[j].rd_sb):
                    continue
            if (can_wait(ops[j], model, j == guard_wait_pc)
                    and 'req_bits' not in pins[j] and sb not in controls[j].req_bits):
                yield j, 'req_bits', sb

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
            groups = (scoreboard_hazards(ops, cfg, controls, model),
                      constant_load_waits(ops, cfg, controls, model))
            for hazards in groups:
                for h in hazards:
                    if not isinstance(h, MissingWait):
                        try:
                            _repair_gap(h, controls, ceilings)
                            increased = True
                        except ValueError as exc:
                            # An earlier unconditional wait can end this SB lifetime.
                            carriers = [e for e in waits(h.path[:-1], h.sb) if not ops[e[0]].guarded]
                            return iter(carriers), str(exc)
                        continue
                    i, j = h.path[0], h.path[-1]
                    if h.sb != PROFILE.none:
                        options = list(waits(h.path, h.sb, h.register, h.guard_wait_pc))
                        if not options:
                            return iter(()), h.describe()
                        if options[0] not in wait_edits:
                            wait_edits.append(options[0])
                        increased = True
                        continue
                    key = i, h.field
                    if h.field in pins[i]:
                        return iter(()), h.describe()
                    if key not in domains:
                        c = controls[i]
                        domains[key] = set(PROFILE.boards) - {c.wr_sb, c.rd_sb, copy_sb}
                        preferred[key] = set()
                    carriers = [k for k in h.path[1:] if can_wait(ops[k], model, k == h.guard_wait_pc)
                                and (k in (j, h.guard_wait_pc) or not ops[k].guarded)]
                    if all('req_bits' in pins[k] for k in carriers):
                        choices = set().union(*(controls[k].req_bits for k in carriers))
                        for k in h.path[1:-1]:
                            choices.update(ops[k].depbar_drains)
                        domains[key].intersection_update(choices)
                    if not domains[key]:
                        return iter(()), f'{h.describe()} conflicts with pinned controls'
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
        for key in sorted(domains, key=lambda k: len(domains[k])):
            choices = domains[key]
            i, field = key
            slots = sorted(choices, key=lambda b: (b not in preferred[key], b in reserved, PROFILE.order.index(b)))
            if batch_claims:
                c = controls[i]
                other = c.rd_sb if field == 'wr_sb' else c.wr_sb
                sb = next((b for b in slots if b != other), None)
                if sb is None:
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
        permitted = {field for field, _ in event_fields(op)}
        if 'copy_commit' in op.protocols:
            permitted.add('wr_sb')
        if not opaque_scoreboard(op):
            for field in ('wr_sb', 'rd_sb'):
                if getattr(c, field) != PROFILE.none and field not in permitted:
                    raise ValueError(f'instruction {i} {op.name}: unsupported pinned {field}')
        if c.wr_sb == c.rd_sb != PROFILE.none and not opaque_scoreboard(op):
            raise ValueError(f'instruction {i}: pinned read/write claims share SB{c.wr_sb}')
        controls.append(c)
        ceilings.append(ceiling)

    while True:
        gaps = list(fixed_gaps(ops, cfg, controls, model))
        if not gaps:
            break
        for gap in gaps:
            _repair_gap(gap, controls, ceilings)

    commits = [i for i in sorted(cfg.reachable) if 'copy_commit' in ops[i].protocols]
    domains = [None]
    if commits:
        allowed = set(PROFILE.boards)
        for i in sorted(cfg.reachable):
            p = pins[i]
            if 'copy_commit' in ops[i].protocols:
                if 'wr_sb' in p:
                    allowed.intersection_update((p['wr_sb'],))
            else:
                allowed.difference_update((p.get('wr_sb'), p.get('rd_sb')))
            if 'copy_use' in ops[i].protocols or 'copy_commit' in ops[i].protocols:
                if 'req_bits' in p:
                    allowed.intersection_update(sb for sb in PROFILE.boards if sb in p['req_bits']
                                                or ops[i].depbar_waits_for(sb))
            if not allowed:
                raise ValueError(f'instruction {i}: pinned controls leave no dedicated copy-group scoreboard')
        named = (op.group_wait for op in ops if op.group_wait is not None)
        domains = [sb for sb in dict.fromkeys(chain(named, (PROFILE.copy_sb,), PROFILE.order)) if sb in allowed]
    last_error = None
    for domain in domains:
        # A domain choice also affects allocation of ordinary register events.
        trial = [replace(c, req_bits=c.req_bits.copy()) for c in controls]
        try:
            copy_sb = copy_protocol(ops, cfg, trial, fill=True, domain=domain)
            complete_claims(ops, cfg, trial, pins, model, copy_sb, ceilings, batch_claims=batch_claims)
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
