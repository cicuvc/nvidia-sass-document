"""Lift observed sm120 scoreboard waits touching target-declared protocol sites."""
from collections import deque
from dataclasses import dataclass, replace

from .catalog_v2 import sm120_backend
from .cfg_schedule import can_wait
from .sass_cfg import machine_control_flow
from .sass_dependencies import machine_operation, Operation
from .sass_latencies import model_for
from .scheduling_profile import PROFILE
from .scoreboard_streams import ScoreboardStream, threshold_operand, verify_bindings


@dataclass(frozen=True, order=True)
class NativeCompletion:
    consumer: int
    producer: int
    field: str
    board: int
    wait: str  # req or zero-valued DEPBAR operand


def _threshold_streams(function, controls, ops, outside):
    """A positive/dynamic threshold samples a counter, not an individual claim."""
    streams = list(function.scoreboard_streams)
    bound = {pc for stream in streams for pc in stream.waits}
    boards = {op.group_wait for pc, op in enumerate(ops)
              if op.group_wait is not None and op.threshold != 0 and pc not in bound}
    for sb in sorted(boards):
        claims = tuple((pc, field) for pc, c in enumerate(controls) for field in ('wr_sb', 'rd_sb')
                       if pc not in outside and getattr(c, field) == sb)
        if not claims:
            continue  # at kernel entry the counter is empty
        waits = tuple(i.id for i in function.instructions if i.id not in outside and
                      (slot := threshold_operand(i)) and i.slots[slot] == sb)
        full = tuple(pc for pc, c in enumerate(controls) if pc not in outside and sb in c.req_bits)
        listed = tuple(i.id for i in function.instructions if i.id not in outside and i.slots.get('scoreboard_list', 0) & (1 << sb))
        streams.append(ScoreboardStream(f'native-counter.{sb}', claims, waits, full, listed))
    return tuple(streams)


def lift_native_protocol(function):
    """Import a complete observed kernel, assuming empty counters at entry.

    A fact (producer PC, claim field) can reach a wait through any CFG arm.
    Reclaiming a board adds a fact. Only a covering full wait kills its facts.
    """
    controls = [inst.complete_controls() for inst in function.instructions]
    boundaries = {i.id for i in function.instructions if any(
        e.kind in ('call', 'return') for e in i.edges)}
    cfg = machine_control_flow(function, 'require')
    model = model_for(sm120_backend()[0].db)
    outside = set(range(len(controls))) - cfg.reachable if cfg.opaque_calls else set()
    ops = [Operation.outside_region() if inst.id in outside else machine_operation(inst, match, model)
           for inst, match in zip(function.instructions, function._matches(), strict=True)]
    streams = _threshold_streams(function, controls, ops, outside)
    function = replace(function, scoreboard_streams=streams)
    verify_bindings(function)
    owned = {site: stream for stream in streams for site in stream.claims}
    waits = {pc: set(edges) for pc, edges in function.completion_waits.items()}
    for pc, op in enumerate(ops):
        if op.manual:
            waits.setdefault(pc, set())
    evidence = set()
    blocks = {block.start: block for block in cfg.blocks}
    # Per-block input is the union of all predecessor outputs. Transfers
    # only generate facts and kill fixed sets, so the fixed point is finite.
    incoming = {}
    work = deque()
    if blocks:
        incoming[0] = [set() for _ in PROFILE.boards]
        work.append(0)
    queued = set(work)
    while work:
        start = work.popleft()
        queued.remove(start)
        pending = [sites.copy() for sites in incoming[start]]
        for pc in blocks[start]:
            op, c = ops[pc], controls[pc]
            for sb in c.req_bits | op.depbar_drains:
                for origin, field in pending[sb]:
                    if (pc not in boundaries and not op.manual and 'req_bits' not in op.external_fields
                            and not ops[origin].manual and field not in ops[origin].external_fields):
                        continue
                    kind = 'req' if sb in c.req_bits else 'operand'
                    evidence.add(NativeCompletion(pc, origin, field, sb, kind))
                    # Stream full/list/zero waits already bind the original
                    # carrier to this counter; avoid adding an ordinary req.
                    stream = owned.get((origin, field))
                    if stream and (pc in stream.full_waits or pc in stream.waits or pc in stream.list_waits):
                        continue
                    waits.setdefault(pc, set()).add((origin, field))
                if not op.guarded and (sb in op.depbar_drains or can_wait(op, model)):
                    pending[sb].clear()
            for field in ('wr_sb', 'rd_sb'):
                sb = getattr(c, field)
                if sb != PROFILE.none:
                    if field not in op.encodable_claims or sb not in PROFILE.boards:
                        raise ValueError(f'i{pc}: invalid observed {field} claim SB{sb}')
                    pending[sb].add((pc, field))

        for target in cfg.successors[blocks[start][-1]]:
            if target not in incoming:
                incoming[target] = [sites.copy() for sites in pending]
            else:
                state = incoming[target]
                if all(sites <= old for sites, old in zip(pending, state, strict=True)):
                    continue
                for old, sites in zip(state, pending, strict=True):
                    old.update(sites)
            if target not in queued:
                work.append(target)
                queued.add(target)
    return replace(function, completion_waits={pc: tuple(sorted(edges)) for pc, edges in sorted(waits.items())},
                   native_completions=tuple(sorted(evidence)))
