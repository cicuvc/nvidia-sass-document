"""Synthesize and verify sm_120 control codes for an ordered SASS region."""
import os
import sys
from .cfg_schedule import verify_controls
from .event_schedule import plan_controls as _automatic_controls
from .sass_cfg import machine_control_flow
from .sass_encoder import EncodeError
from .operand import Sched
from .scheduling_profile import PROFILE
from .scoreboard_streams import check_owners
from .pinned_schedule import schedule_pinned
from .sass_dependencies import machine_operation
from .sass_latencies import model_for


def _insert(source, sites, brackets):
    pieces = []
    start = 0
    for (left, right), bracket in zip(sites, brackets, strict=True):
        pieces.extend((source[start:left], bracket))
        start = right
    return ''.join(pieces) + source[start:]


def _bound_schedule(program, matcher, *, synthesize, indirect_targets,
                    indirect_policy, latency_profile=None):
    from .arch import current
    if current().name != 'sm120':
        raise ValueError('automatic control codes currently require sm120')
    from .machine_ir import lower_bound_program
    function = lower_bound_program(program, matcher.db, indirect_targets=indirect_targets)
    controls = machine_controls(function, synthesize=synthesize, indirect_policy=indirect_policy,
                                latency_profile=latency_profile)
    if synthesize:
        for inst, control in zip(program.instructions, controls, strict=True):
            inst.sched = control


def machine_controls(function, *, synthesize, indirect_policy, latency_profile, owners=None):
    from .catalog_v2 import sm120_backend
    if function.target != "sm120":
        raise ValueError("automatic control codes currently require sm120")
    matcher, encoder = sm120_backend()
    model = model_for(matcher.db)
    if latency_profile is not None:
        model = model.with_raw_gap_rules(latency_profile, matcher.db)
    function.check_completion_waits()
    cfg = machine_control_flow(function, indirect_policy)
    matches = list(function._matches())
    pins, ops, required = [], [], []
    all_boards = frozenset(PROFILE.boards)
    waits = function.completion_waits
    declared = set(waits)
    declared.update(origin for sources in waits.values() for origin, _ in sources)
    bound_fields = {(pc, field): sb for sb, sites in (owners or {}).items() for pc, field in sites}
    free = True
    for i, (inst, match) in enumerate(zip(function.instructions, matches, strict=True)):
        if 'dynamic_register_range' in inst.missing:
            raise ValueError(f'instruction {i} {inst.mnemonic}: indexed register footprint requires dynamic_register_range')
        pin = dict(inst.pins)
        if inst.required_waits or any(bound_fields.get((i, k)) != v for k, v in pin.items()):
            free = False
        floor = all_boards if i in cfg.drains else inst.required_waits
        if not inst.required_waits <= all_boards or not floor <= pin.get('req_bits', floor) <= all_boards:
            raise ValueError(f'instruction {i}: required waits conflict with scoreboard domain or pinned mask')
        # A nonzero sixth field can select a mode even when yield is a hole
        # (e.g. NOP batch 1 needs END_GROUP, whereas FFMA reuse needs WAIT).
        if pin.get('batch_t') and 'yield_val' not in pin:
            bits = pin['batch_t']
            slots = inst.opex_reuse_slots
            reuse = sorted(slot for slot, bit in slots if bits & bit)
            batch = 0 if slots else bits
            modes = {int(row['mode'] != 'wait') for row in inst.description['controls']['domain']
                     if row['mode'] != 'drain' and batch in row['batch'] and reuse in row['reuse']}
            if len(modes) == 1:
                pin['yield_val'], = modes
        required.append(floor)
        pins.append(pin)
        op = machine_operation(inst, match, model)
        if op.manual and synthesize and i not in declared and not floor and not ({'wr_sb', 'rd_sb', 'req_bits'} & pin.keys()):
            raise ValueError(f'instruction {i} {op.name}: requires explicit scoreboard annotations for its memory protocol')
        fixed = PROFILE.fixed_control(op.name)
        if fixed is not None:
            stall, yield_val = fixed
            if (('stall' in pin and pin['stall'] != stall) or
                    ('yield_val' in pin and pin['yield_val'] != yield_val)):
                raise ValueError(f'instruction {i} {op.name}: fixed control requires '
                                 f'stall={stall} yield={yield_val}')
            pin['stall'] = stall
            pin['yield_val'] = yield_val
        ops.append(op)
    for pc, sources in waits.items():
        for origin, field in sources:
            if field not in ops[origin].encodable_claims:
                raise ValueError(f'i{origin}: cannot encode {field} completion for i{pc}')
            ops[origin].completion_users.setdefault(field, set()).add(pc)
    if synthesize and (free or waits):
        candidate = _automatic_controls(ops, cfg, model, owners=owners)
        controls = _encoded_controls(encoder, matches, candidate)
        verify_controls(ops, cfg, controls, model)
    elif synthesize:
        controls = _complete_controls(ops, cfg, pins, model, encoder, matches, required, owners)
    else:
        controls = _encoded_controls(encoder, matches, [i.complete_controls() for i in function.instructions])
        verify_controls(ops, cfg, controls, model)
    for i, (pin, c) in enumerate(zip(pins, controls, strict=True)):
        if not required[i] <= c.req_bits or any(getattr(c, k) != v for k, v in pin.items()):
            raise ValueError(f'instruction {i}: controls disagree with pinned fields')
    return controls


def _encoded_controls(encoder, matches, controls):
    decoded = []
    for i, (result, c) in enumerate(zip(matches, controls, strict=True)):
        try:
            lo, hi = encoder.encode(result, c)
        except EncodeError as exc:
            raise ValueError(f"instruction {i} {result.variant['mnemonic']}: {exc}") from exc
        word = hi << 64 | lo
        mask = PROFILE.field(word, 'req_bits')
        actual = Sched(wr_sb=PROFILE.field(word, 'wr_sb'), rd_sb=PROFILE.field(word, 'rd_sb'),
                       req_bits={b for b in PROFILE.boards if mask & (1 << b)},
                       stall=PROFILE.field(word, 'stall'), yield_val=1 - PROFILE.field(word, 'keep_group'),
                       batch_t=(word >> 122) & 0x7)
        if actual != c:
            raise ValueError(f"instruction {i} {result.variant['mnemonic']} cannot encode control {c}")
        if actual.stall == 0:
            if actual.yield_val != 1:
                raise ValueError(f'instruction {i}: stall 0 must encode DRAIN with yield=1')
        elif not 1 <= actual.stall <= (PROFILE.max_stall if actual.yield_val else PROFILE.max_wait):
            raise ValueError(f'instruction {i}: unsupported stall/yield {actual.stall}/{actual.yield_val}')
        decoded.append(actual)
    return decoded


def verify_sass(source: str, *, arch: str | None = None, indirect_targets=None,
                indirect_policy="require", instruction_inputs=None,
                latency_profile=None) -> None:
    """Check encoded controls of a complete, explicitly scheduled sm_120 region."""
    from . import _using_arch, _prepare_program
    with _using_arch(arch):
        _prepare_program(source, verify=True, indirect_targets=indirect_targets,
                         indirect_policy=indirect_policy,
                         instruction_inputs=instruction_inputs,
                         latency_profile=latency_profile)


def _complete_controls(ops, cfg, pins, model, encoder, matches, required, owners):
    def checked(candidate):
        if owners:
            check_owners(candidate, owners)
        decoded = _encoded_controls(encoder, matches, candidate)
        verify_controls(ops, cfg, decoded, model)
        return decoded

    if all({'wr_sb', 'rd_sb', 'req_bits', 'stall', 'yield_val'} <= p.keys() for p in pins):
        return checked([Sched(**p) for p in pins])
    # Keep the normal allocator's coloring where the fixed fields permit it.
    # This avoids searching the rest of a large kernel for a local annotation.
    candidate = None
    try:
        candidate = _automatic_controls(ops, cfg, model)
        for c, p, floor in zip(candidate, pins, required, strict=True):
            for field, value in p.items():
                setattr(c, field, value)
            c.req_bits = set(c.req_bits) | floor
            if 'yield_val' not in p:
                c.yield_val = PROFILE.yield_for(c.stall)
        return checked(candidate)
    except ValueError as exc:
        if os.environ.get("SASS_SCHED_TRACE") == "1":
            print(f"sched: automatic controls failed, trying pinned search: {exc}",
                  file=sys.stderr, flush=True)
        # A fixed mask or timing can require a different allocation.
        pass
    # A large partially pinned CFG often admits the first legal color in
    # every domain. Verify that joint choice, then restart from the original
    # pins if choices on different paths conflict.
    try:
        return checked(schedule_pinned(ops, cfg, pins, model, batch_claims=True, required=required, reserved=owners))
    except ValueError:
        pass
    return checked(schedule_pinned(ops, cfg, pins, model, seed=candidate, required=required, reserved=owners))


def schedule_sass(source: str, *, arch: str | None = None, indirect_targets=None,
                  indirect_policy="require", instruction_inputs=None,
                  latency_profile=None) -> str:
    """Fill missing controls on sm_120. A ? leaves a bracket field free."""
    from . import _using_arch, _prepare_program
    with _using_arch(arch):
        program, _, _ = _prepare_program(source, auto_schedule=True, indirect_targets=indirect_targets,
                         indirect_policy=indirect_policy,
                         instruction_inputs=instruction_inputs,
                         latency_profile=latency_profile)
        edits = list(program.replacements)
        for inst in program.instructions:
            entry = program.sites.get(id(inst))
            if entry is None:
                continue
            site, _ = entry
            left, right = site
            if left != right and '?' not in source[left:right]:
                continue
            c = inst.sched
            req = ','.join(map(str, sorted(c.req_bits)))
            edits.append((site, f'[{c.wr_sb}:{c.rd_sb}:{{{req}}}:{c.stall}:{c.yield_val}]'))
        return _insert(source, *zip(*sorted(edits))) if edits else source
