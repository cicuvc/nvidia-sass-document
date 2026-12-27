"""Expand converged warp operations and model REDUX's uniform result."""
from __future__ import annotations

from dataclasses import replace

from .model import Inst, Reg

_REDUCTIONS = {"add": ".SUM", "and": "", "or": ".OR", "xor": ".XOR",
               "min": ".MIN.S32", "max": ".MAX.S32", "umin": ".MIN", "umax": ".MAX"}
_VOTES = {"any": "ANY", "all": "ALL", "uni": "EQ"}


def matrix(name: str) -> str:
    """Map the selected dense row/column tensor modes to SASS spellings."""
    shape, _, types = name.removeprefix("llvm.nvvm.mma.").partition(".row.col.")
    if shape == "m16n8k16" and types in ("bf16", "f32.f32"):
        fmt = "BF16" if types == "bf16" else "F16"
        return f"HMMA.16816.F32.{fmt} $0, $1, $2, $3"
    if shape == "m16n8k32":
        if types in ("u8", "s8", "s8.u8", "u8.s8"):
            a, *b = types.upper().split(".")
            return f"IMMA.16832.{a}.{b[0] if b else a} $0, $1.ROW, $2.COL, $3"
        if types.startswith("f32.") and types.endswith(".f32"):
            a, b = types.upper().split(".")[1:3]
            return f"QMMA.16832.F32.{a}.{b} $0, $1, $2, $3"
    raise ValueError(f"unsupported matrix intrinsic {name}")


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
