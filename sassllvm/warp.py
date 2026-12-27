"""Expand converged warp operations and model REDUX's uniform result."""
from __future__ import annotations

from dataclasses import replace

from .model import Inst, Reg

_REDUCTIONS = {"add": ".SUM", "and": "", "or": ".OR", "xor": ".XOR",
               "min": ".MIN.S32", "max": ".MAX.S32", "umin": ".MIN", "umax": ".MAX"}
_VOTES = {"any": "ANY", "all": "ALL", "uni": "EQ"}


def warp(inst: Inst, mi, regs):
    op = mi["op"]
    name = mi.get("intrinsic", "").split(".")
    if op in ("SHFL", "SHFL_P"):
        mode = name[-2].upper()
        operands = "PT, $0, $1, $2, $3" if op == "SHFL" else "$1, $0, $2, $3, $4"
        text = f"SHFL.{mode} {operands}"
    elif op == "REDUX":
        # A separate MOV allows independent scheduling and pressure tracking.
        tmp = f"{inst.id}.ur"
        regs[tmp] = Reg("UR")
        yield replace(inst, text=f"REDUX{_REDUCTIONS[name[-1]]} $0, $1",
                      defs=(tmp,), effect="fence")
        yield Inst(inst.id + ".mov", "MOV $0, $1", inst.defs, (tmp,), origin=inst.origin)
        return
    elif op == "BALLOT":
        text = "VOTE.ANY $0, PT, $1"
    elif op == "VOTE":
        text = f"VOTE.{_VOTES[name[-2]]} $0, $1"
    elif op == "ACTIVE_MASK":
        text = "VOTE.ANY $0, PT, PT"
    elif op.startswith("MATCH_"):
        wide = ".U64" if op.endswith("64") else ""
        if op.startswith("MATCH_ANY"):
            text = f"MATCH.ANY{wide} $0, $1"
        else:
            text = f"MATCH.ALL{wide} $1, $0, $2"
    elif op == "WARPSYNC":
        text = "WARPSYNC.ALL"
    else:
        raise ValueError(f"{inst.id}: unknown warp opcode {op}")
    yield replace(inst, text=text, effect="fence")
