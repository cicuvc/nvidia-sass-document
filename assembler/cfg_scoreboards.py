"""Opt-in co-claims for sm120 control flow, with a warp-wide credit bound."""
from collections import defaultdict, deque
from dataclasses import dataclass

from .scheduling_profile import PROFILE


def can_wait(op, model, guard_result=False):
    return (op.effects.wait_group is None or op.name in model.groups[op.effects.wait_group]
            or (guard_result and op.effects.wait_for_exec))


@dataclass(frozen=True)
class Sharing:
    boards: frozenset[int]
    histories: int

    @property
    def limit(self):
        return PROFILE.capacity // self.histories


def _all_participate(inst):
    return inst.slots.get("Pp") == 7 and not inst.slots.get("Pp_not")


def uniform_up_branch(inst):
    return (inst.opcode in ("BRA.U", "BRA.U.ALL") and inst.exec.literal is True
            and _all_participate(inst) and "UPq" in inst.slots)


def _histories(function, cfg, *, uniform_up=False):
    """Bound the number of distinct lane control histories from one group.

    A split can execute both successors, even if they eventually meet at
    the same PC. Never collapse histories at a join. One uniform branch
    chooses only one successor per group. Count finite prefixes starting
    with one leaf per block, saturating at the warp width even on cycles.
    """
    parents = defaultdict(list)
    tails = {}
    for block in cfg.blocks:
        inst = function.instructions[block[-1]]
        # Include terminal edges, and both arms of a branch to fall-through.
        targets = tuple(e.target for e in inst.edges)
        # Machine IR omits fall-through beyond a fragment's last PC.
        # Count a possible exiting group even for a trailing backedge.
        if (inst.id == len(function.instructions) - 1 and inst.mnemonic in ("BRA", "EXIT")
                and (inst.guard or inst.opcode != inst.mnemonic or not _all_participate(inst))):
            targets += (None,)
        for target in targets:
            if target is not None:
                parents[target].append(block.start)
        # The bounded policy only relies on the measured Pg reduction.
        uniform = (inst.opcode in ("BRA.U.ANY", "BRA.U.ALL")
                   and _all_participate(inst) and "UPq" not in inst.slots)
        # In the grouped policy a plain uniform-predicate gate also
        # selects one successor per issuing group. A per-lane guard or
        # participation predicate keeps the ordinary split bound.
        if uniform_up and uniform_up_branch(inst):
            uniform = True
        tails[block.start] = targets, uniform

    count = dict.fromkeys(tails, 1)
    work = deque(reversed(tails))
    while work:
        pc = work.popleft()
        targets, uniform = tails[pc]
        if not targets:
            continue
        children = (count[t] if t is not None else 1 for t in targets)
        bound = max(children) if uniform else min(32, sum(children))
        if bound > count[pc]:
            count[pc] = bound
            work.extend(parents[pc])
    return count[0]


def sharing_policy(function, cfg, ops, owners):
    """Only ordinary counters of closed direct CFGs opt into sharing."""
    if cfg.linear or function.cfg_scoreboards == "conservative":
        return None
    if cfg.opaque_calls or cfg.drains or function.completion_waits:
        return None
    if owners is None:
        # Verification sees decoded bindings instead of allocator ownership.
        excluded = set()
        for stream in function.scoreboard_streams:
            pc, field = stream.claims[0]
            excluded.add(function.instructions[pc].controls[field])
    else:
        excluded = set(owners)
    for pc in cfg.reachable:
        inst, op = function.instructions[pc], ops[pc]
        if op.manual or op.external_fields or op.name in ("WARPSYNC", "BPT", "PREEXIT"):
            return None
        if op.name not in ("BRA", "EXIT") and any(e.kind != "next" for e in inst.edges):
            return None
        if op.name in PROFILE.execution_boundaries:
            if op.name not in ("BSYNC", "BSSY") or op.guarded or not _all_participate(inst):
                return None
        if op.name in PROFILE.commit_ops and owners is None:
            # Never treat an imported copy counter as an ordinary claim.
            excluded.add(inst.controls.get("wr_sb"))
        # Do not change the credit sequence of an explicit threshold.
        if op.group_wait is not None:
            excluded.add(op.group_wait)
    boards = frozenset(PROFILE.boards) - excluded
    histories = _histories(function, cfg, uniform_up=function.cfg_scoreboards == "grouped")
    if boards and histories <= PROFILE.capacity:
        return Sharing(boards, histories)
    return None


def bounded_credits(ops, cfg, controls, model, *, repair=False):
    """Bound outstanding ordinary claims on every path, including backedges.

    Charge each pending dynamic claim to a history that issued it and
    still owes it. One history can owe at most floor(capacity/histories)
    claims. This bound never uses a sibling group's wait. A guarded wait
    can be skipped, even when its executing path drains and reclaims.
    """
    policy = cfg.sharing
    blocks = {block.start: block for block in cfg.blocks}
    incoming = {0: [0] * len(PROFILE.boards)}
    pending = deque([0])
    while pending:
        start = pending.popleft()
        counts = incoming[start].copy()
        block = blocks[start]
        for pc in block:
            op, c = ops[pc], controls[pc]
            effective = can_wait(op, model)
            if not op.guarded:
                for sb in op.depbar_drains:
                    counts[sb] = 0
                if effective:
                    for sb in c.req_bits:
                        counts[sb] = 0
            for sb in (c.wr_sb, c.rd_sb):
                if sb not in policy.boards:
                    continue
                if effective and sb in c.req_bits:
                    counts[sb] = max(counts[sb], 1)
                elif counts[sb] < policy.limit:
                    counts[sb] += 1
                elif repair and effective and not op.guarded:
                    c.req_bits.add(sb)
                    counts[sb] = 1
                else:
                    raise ValueError(f'SB{sb} capacity exceeded at instruction {pc}: '
                                     f'limit {policy.limit} per path for {policy.histories} histories')
        for target in cfg.successors[block[-1]]:
            old = incoming.get(target)
            if old is None:
                incoming[target] = counts.copy()
            elif any(x > y for x, y in zip(counts, old)):
                # Earlier overestimates after a repair can only add waits.
                incoming[target] = list(map(max, counts, old))
            else:
                continue
            pending.append(target)
