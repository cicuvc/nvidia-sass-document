"""Synthesize and verify sm_120 control codes for an ordered SASS region."""
from dataclasses import replace

from .cfg_schedule import can_wait, event_fields, opaque_issue_gap, verify_controls
from .cfg_scoreboards import sharing_policy
from .event_schedule import plan_controls as _automatic_controls
from .loop_timing import prefer_closed_backedges
from .sass_cfg import machine_control_flow
from .sass_encoder import EncodeError
from .operand import Sched
from .scheduling_profile import PROFILE

from .scoreboard_streams import bindings, check_owners, native_copy_streams
from .sass_dependencies import Operation, machine_operation
from .sass_latencies import model_for


def _insert(source, sites, brackets):
    pieces = []
    start = 0
    for (left, right), bracket in zip(sites, brackets, strict=True):
        pieces.extend((source[start:left], bracket))
        start = right
    return ''.join(pieces) + source[start:]


def _bound_schedule(program, matcher, *, synthesize, indirect_targets,
                    indirect_policy, latency_profile=None, completion_waits=None):
    from .arch import current
    if current().name != 'sm120':
        raise ValueError('automatic control codes currently require sm120')
    from .machine_ir import lower_bound_program
    function = lower_bound_program(program, matcher.db, indirect_targets=indirect_targets,
                                   completion_waits=completion_waits)
    function = replace(function, scoreboard_streams=native_copy_streams(function))
    if not synthesize:
        function.verify_schedule(indirect_policy=indirect_policy, latency_profile=latency_profile)
        return
    _, controls = allocate_controls(function, physical_operands=True, indirect_policy=indirect_policy,
                                    latency_profile=latency_profile)
    for inst, control in zip(program.instructions, controls, strict=True):
        inst.sched = control


def allocate_controls(function, *, latency_profile, indirect_policy, physical_operands=False, sampling=None):
    candidates = (bindings(function, physical_operands=physical_operands)
                  if function.scoreboard_streams else ((function, {}),))
    error = ValueError('no distinct scoreboards available for the declared streams')
    for bound, owners in candidates:
        try:
            controls = machine_controls(bound, synthesize=True, latency_profile=latency_profile,
                                        indirect_policy=indirect_policy, owners=owners, sampling=sampling)
            return bound, controls
        except ValueError as exc:
            error = exc
    raise error


def machine_controls(function, *, synthesize, indirect_policy, latency_profile, owners=None,
                     retime=None, sampling=None):
    from .catalog_v2 import sm120_backend
    if function.target != "sm120":
        raise ValueError("automatic control codes currently require sm120")
    if function.cfg_scoreboards not in ("conservative", "bounded", "grouped"):
        raise ValueError(f"unknown CFG scoreboard policy: {function.cfg_scoreboards!r}")
    matcher, encoder = sm120_backend()
    model = model_for(matcher.db)
    if latency_profile is not None:
        model = model.with_raw_gap_rules(latency_profile, matcher.db, catalog=matcher)
    function.check_completion_waits()
    cfg = machine_control_flow(function, indirect_policy)
    matches = list(function._matches())
    ops = []
    waits = function.completion_waits
    declared = set(waits)
    declared.update(origin for sources in waits.values() for origin, _ in sources)
    for stream in function.scoreboard_streams:
        declared.update(pc for pc, _ in stream.claims)
        declared.update(stream.waits)
        declared.update(stream.full_waits)
        declared.update(stream.list_waits)
    if cfg.opaque_calls and declared - cfg.reachable:
        raise ValueError(f'protocol sites outside the caller CFG: {sorted(declared - cfg.reachable)}')
    for i, (inst, match) in enumerate(zip(function.instructions, matches, strict=True)):
        if cfg.opaque_calls and i not in cfg.reachable:
            if not inst.controls:
                raise ValueError(f'i{i}: supply controls for code outside the caller CFG')
            ops.append(Operation.outside_region())
            continue
        if 'dynamic_register_range' in inst.missing:
            raise ValueError(f'instruction {i} {inst.mnemonic}: indexed register footprint requires dynamic_register_range')
        op = machine_operation(inst, match, model)
        if synthesize and op.manual and i not in declared:
            raise ValueError(f'instruction {i} {op.name}: declare completion_waits for its memory protocol')
        ops.append(op)
    if function.required_reuse:
        from .reuse_planner import bind_required_groups
        bind_required_groups(function, ops)
    for pc, sources in waits.items():
        for origin, field in sources:
            if field not in ops[origin].encodable_claims:
                raise ValueError(f'i{origin}: cannot encode {field} completion for i{pc}')
            ops[origin].completion_users.setdefault(field, set()).add(pc)
    # An opaque callee can read or overwrite any ABI register. Give each
    # reaching variable-latency access a claim even without a visible user.
    if cfg.opaque_calls:
        # Find the first effective return wait on every path. An unguarded
        # control-only transfer such as BSYNC may precede that carrier.
        drains = set(cfg.drains)
        seen = set()
        pending = [pc for call in cfg.opaque_calls for pc in cfg.successors[call]]
        while pending:
            pc = pending.pop()
            if pc in seen:
                continue
            seen.add(pc)
            op = ops[pc]
            if can_wait(op, model):
                drains.add(pc)
                if not op.guarded:
                    continue
            elif (op.reads or any(kind != 'CONTROL' for kind, _ in op.writes)
                  or function.instructions[pc].description['memory'] or op.encodable_claims or op.manual):
                raise ValueError(f'i{pc} {op.name}: call return needs a full wait before this access')
            pending.extend(cfg.successors[pc])
        cfg.drains = frozenset(drains)
        parents = {pc: [] for pc in cfg.reachable}
        for pc in parents:
            for target in cfg.successors[pc]:
                parents[target].append(pc)
        for site in cfg.opaque_calls:
            # The callee may immediately read the RPC produced by CALL itself.
            op = ops[site]
            op.minimum = max(op.minimum, opaque_issue_gap(op, model))
            seen, pending = set(), parents[site].copy()
            while pending:
                pc = pending.pop()
                if pc in seen:
                    continue
                seen.add(pc)
                op = ops[pc]
                fields = set(op.external_fields & op.encodable_claims)
                for event, regs in event_fields(op):
                    if regs:
                        field = next((f for f in op.claim_fields(event) if f in op.encodable_claims), None)
                        if field is None:
                            raise ValueError(f'i{pc}: no encodable {event} before opaque call i{site}')
                        fields.add(field)
                for field in fields:
                    op.completion_users.setdefault(field, set()).add(site)
                if pc not in cfg.opaque_calls or op.guarded:
                    pending.extend(parents[pc])
    # A declared counter can contain a legal claim even when the instruction
    # discards its result. Keep that field visible to claim validation.
    for stream in function.scoreboard_streams:
        for pc, field in stream.claims:
            ops[pc].completion_users.setdefault(field, set())
    cfg.sharing = sharing_policy(function, cfg, ops, owners)
    if synthesize:
        reuse_masks = {inst.id: inst.planned_reuse for inst in function.instructions if inst.planned_reuse}
        assigned = {site: sb for sb, sites in (owners or {}).items() for site in sites}
        for inst in function.instructions:
            if ((not cfg.opaque_calls or inst.id in cfg.reachable) and inst.mnemonic in PROFILE.commit_ops
                    and inst.controls.get('wr_sb') != PROFILE.none and (inst.id, 'wr_sb') not in assigned):
                raise ValueError(f'i{inst.id}: copy commit requires a declared scoreboard_streams protocol')
        full_waits = [(pc, assigned[stream.claims[0]]) for stream in function.scoreboard_streams
                      for pc in stream.full_waits]
        grouped = (function.cfg_scoreboards == "grouped" and not owners and not declared
                   and not any(op.external_fields or op.manual for op in ops))
        candidate = _automatic_controls(ops, cfg, model, owners=owners, full_waits=full_waits,
                                        reuse_masks=reuse_masks, sampling=sampling, grouped=grouped)
        if grouped:
            prefer_closed_backedges(function, cfg, ops, candidate)
    else:
        candidate = [i.complete_controls() for i in function.instructions]
    if cfg.opaque_calls:
        for inst in function.instructions:
            if inst.id not in cfg.reachable:
                candidate[inst.id] = inst.complete_controls()
    controls = _encoded_controls(encoder, matches, candidate)
    verify_controls(ops, cfg, controls, model)
    if owners:
        check_owners(controls, owners, cfg.reachable if cfg.opaque_calls else None)
    for pc in cfg.drains:
        if controls[pc].req_bits != set(PROFILE.boards):
            raise ValueError(f'instruction {pc}: indirect drain requires all scoreboards')
    if retime is not None:
        candidate = retime(ops, cfg, controls, model)
        controls = _encoded_controls(encoder, matches, candidate)
        verify_controls(ops, cfg, controls, model)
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
                latency_profile=None, completion_waits=None) -> None:
    """Check encoded controls of a complete, explicitly scheduled sm_120 region."""
    from . import _using_arch, _prepare_program
    with _using_arch(arch):
        _prepare_program(source, verify=True, indirect_targets=indirect_targets,
                         indirect_policy=indirect_policy,
                         instruction_inputs=instruction_inputs,
                         latency_profile=latency_profile, completion_waits=completion_waits)


def schedule_sass(source: str, *, arch: str | None = None, indirect_targets=None,
                  indirect_policy="require", instruction_inputs=None,
                  latency_profile=None, completion_waits=None) -> str:
    """Schedule sm120 instructions and replace any observed control brackets."""
    from . import _using_arch, _prepare_program
    with _using_arch(arch):
        program, _, _ = _prepare_program(source, auto_schedule=True, indirect_targets=indirect_targets,
                         indirect_policy=indirect_policy,
                         instruction_inputs=instruction_inputs,
                         latency_profile=latency_profile, completion_waits=completion_waits)
        edits = list(program.replacements)
        for inst in program.instructions:
            if (site := program.sites.get(id(inst))) is not None:
                edits.append((site, _bracket(inst.sched)))
        for site, (text, nodes) in program.expansions:
            edits.append((site, _insert(text, [span for _, span in nodes],
                                       [_bracket(inst.sched) for inst, _ in nodes])))
        return _insert(source, *zip(*sorted(edits))) if edits else source


def _bracket(c):
    req = ','.join(map(str, sorted(c.req_bits)))
    batch = f':{c.batch_t}' if c.batch_t else ''
    return f'[{c.wr_sb}:{c.rd_sb}:{{{req}}}:{c.stall}:{c.yield_val}{batch}]'
