"""Measured issue-group preferences for opt-in sm120 scalar loops."""

from .cfg_scoreboards import uniform_up_branch
from .scheduling_profile import PROFILE


def _independent_chains(instructions, body, ops, predicate):
    accumulators, other = set(), set()
    tests_counter = False
    for pc in body:
        inst, op = instructions[pc], ops[pc]
        if inst.exec.literal is not True:
            return False
        if inst.opcode in ("FFMA", "IMAD"):
            # Each chain updates its own accumulator. Exclude interleaved
            # dependencies between chains, even when the branch has W1.
            dest = ("GPR", inst.slots.get("Rd"))
            if dest not in op.writes or dest not in op.reads:
                return False
            accumulators.add(dest)
            other.update(r for r in op.reads if r != dest)
        elif inst.mnemonic == "UISETP":
            tests_counter = inst.slots.get("UPu") == predicate
        elif inst.opcode == "HFMA2" and not op.reads:
            # A constant multiplier can be materialized at the loop head.
            other.update(op.writes)
        elif inst.opcode != "UIADD3":
            return False
    return tests_counter and len(accumulators) >= 2 and accumulators.isdisjoint(other)


def prefer_closed_backedges(function, cfg, ops, controls):
    """End the issue group at a W1 uniform branch over an arithmetic loop.

    The GB202 measurements in experiments/sm120_schedule/check_backedge.py
    show a throughput gain for independent multiply-add chains. Keep this a
    preference in synthesis. W1 is still legal when verifying supplied code.
    """
    if cfg.sharing is None or cfg.sharing.histories != 1:
        return
    instructions = function.instructions
    for block in cfg.blocks:
        pc = block[-1]
        branch, choice = instructions[pc], controls[pc]
        if (choice.stall != 1 or choice.yield_val or choice.batch_t or ops[pc].keep_group_for
                or branch.opcode != "BRA.U" or not uniform_up_branch(branch)
                or branch.slots["UPq"] == 7 or block.start not in cfg.successors[pc]
                or PROFILE.fixed_control("BRA") is not None):
            continue
        # A wait in the header can protect the counter's initial LDCU.
        # The loop itself never makes a claim or waits at a later site.
        if any((i != block.start and controls[i].req_bits) or controls[i].wr_sb != PROFILE.none
               or controls[i].rd_sb != PROFILE.none for i in block):
            continue
        if _independent_chains(instructions, block[:-1], ops, branch.slots["UPq"]):
            choice.stall, choice.yield_val = 6, 1
