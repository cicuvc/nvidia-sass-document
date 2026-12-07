"""Lift native memory-protocol waits for the CUTLASS replay fixtures."""
from dataclasses import replace

from assembler.catalog_v2 import sm120_backend
from assembler.cfg_schedule import can_wait, event_fields
from assembler.sass_cfg import machine_control_flow
from assembler.sass_dependencies import machine_operation
from assembler.sass_latencies import model_for


def schedule_native_protocol(function, reuse="off"):
    # Carry dependencies touching a protocol site through to each reachable
    # native waiter. Register hazards are reconstructed by the scheduler.
    cfg = machine_control_flow(function, 'require')
    model = model_for(sm120_backend()[0].db)
    ops = [machine_operation(inst, match, model)
           for inst, match in zip(function.instructions, function._matches(), strict=True)]
    waits = {pc: [] for pc, op in enumerate(ops) if op.manual}
    for pc in sorted(cfg.reachable):
        producer = ops[pc]
        available = dict(event_fields(producer)).keys() | producer.external_fields
        for field in ("wr_sb", "rd_sb"):
            if field not in available:
                continue
            sb = function.instructions[pc].controls[field]
            if sb == 7:
                continue
            pending = list(cfg.successors[pc])
            seen = set()
            while pending:
                use = pending.pop()
                if use in seen:
                    continue
                seen.add(use)
                consumer = ops[use]
                if sb in function.instructions[use].controls['req_bits']:
                    guard_use = field == 'wr_sb' and use in cfg.exec_users.get(pc, ())
                    if ((producer.manual or producer.external_fields or consumer.manual or consumer.external_fields)
                            and can_wait(consumer, model, guard_use)):
                        waits.setdefault(use, []).append((pc, field))
                    if not consumer.guarded and can_wait(consumer, model):
                        continue
                if sb not in consumer.depbar_drains or consumer.guarded:
                    pending.extend(cfg.successors[use])
    function = replace(function, completion_waits={pc: tuple(edges) for pc, edges in waits.items()})
    if reuse != "off":
        function = function.plan_reuse(add=reuse == "planned").function
    scheduled = function.schedule()
    scheduled.verify_schedule()
    return scheduled
