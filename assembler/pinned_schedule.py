"""Complete hard control-field assignments using the scheduler's path constraints."""
from dataclasses import replace

from .cfg_schedule import (MissingWait, claim_req_gaps, async_groups, group_domains,
                           validate_claims, fixed_gaps, _repair_gap, scoreboard_hazards)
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
                tokens = [b.strip() for b in members.split(',')] if members else []
                if tokens and tokens[-1] == '?':
                    name = 'required_waits'
                    tokens.pop()
                bits = {int(b, 0) for b in tokens}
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


def _batch_claims(ops, cfg, controls, pins, model, group_boards, ceilings):
    """Try one joint coloring, collecting waits for the chosen claims in batches."""
    base = [c.stall for c in controls]
    reserved = set()
    for p in pins:
        reserved.update(p.get('req_bits', ()))
        reserved.update((p.get('wr_sb', PROFILE.none), p.get('rd_sb', PROFILE.none)))

    while True:
        for c, stall in zip(controls, base):
            c.stall = stall
        for gap in claim_req_gaps(ops, cfg, controls):
            _repair_gap(gap, controls, ceilings)
        # Choose the most constrained decision first. In particular, a locked
        # consumer mask can determine a producer's SB across several CFG arms.
        domains = {}
        reasons = {}
        preferred = {}
        while True:
            increased = False
            wait_edits = set()
            for h in scoreboard_hazards(ops, cfg, controls, model):
                if not isinstance(h, MissingWait):
                    _repair_gap(h, controls, ceilings)
                    increased = True
                    continue
                i, j = h.path[0], h.path[-1]
                if h.sb != PROFILE.none:
                    carrier = next((k for k in h.carriers(ops, controls, model, h.sb)
                                    if 'req_bits' not in pins[k] and h.sb not in controls[k].req_bits), None)
                    if carrier is None:
                        raise ValueError(h.describe())
                    wait_edits.add((carrier, h.sb))
                    increased = True
                    continue
                fields = [f for f in ops[i].claim_fields(h.field) if f not in pins[i]]
                if not fields:
                    raise ValueError(h.describe())
                available = set(PROFILE.boards) - {controls[i].wr_sb, controls[i].rd_sb} - group_boards
                possibilities = {}
                for field in fields:
                    candidate = h
                    if field != h.field:
                        users = cfg.exec_users.get(i, frozenset()) if field == 'wr_sb' else frozenset()
                        candidate = replace(h, placement=replace(h.placement, exec_users=users))
                    choices = available & domains.get((i, field), available)
                    allowed = set()
                    for k in candidate.carriers(ops, controls, model, h.sb):
                        if 'req_bits' not in pins[k]:
                            break
                        allowed.update(controls[k].req_bits)
                    else:
                        for k in h.path[1:-1]:
                            allowed.update(ops[k].depbar_drains)
                        choices &= allowed
                    if choices:
                        possibilities[field] = choices
                if not possibilities:
                    raise ValueError(f'{h.describe()} conflicts with pinned controls')
                field, choices = next(iter(possibilities.items()))
                key = i, field
                domains[key] = choices
                preferred.setdefault(key, set())
                preferred[key].update(controls[j].req_bits)
                reasons[key] = h
            if wait_edits:
                for j, sb in wait_edits:
                    controls[j].req_bits.add(sb)
                for gap in claim_req_gaps(ops, cfg, controls):
                    _repair_gap(gap, controls, ceilings)
            if not increased:
                break
        if not domains:
            return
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
                raise ValueError(reasons[key].describe())
            setattr(c, field, sb)


def schedule_pinned(ops, cfg, pins, model, *, batch_claims=False, seed=None, required=None, reserved=None):
    from .path_constraints import complete_paths

    controls, ceilings = [], []
    for i, (op, p) in enumerate(zip(ops, pins, strict=True)):
        c = Sched(**p)
        c.req_bits = set(c.req_bits)
        if required:
            c.req_bits.update(required[i])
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
            group_boards.update(reserved or ())
            if batch_claims:
                _batch_claims(ops, cfg, trial, pins, model, group_boards, ceilings)
            else:
                complete_paths(ops, cfg, trial, pins, model, group_boards, ceilings, seed)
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
