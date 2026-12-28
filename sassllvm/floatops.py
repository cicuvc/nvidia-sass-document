"""SASS templates for explicit rounding, extrema and sign transport."""
from dataclasses import replace

from .model import Inst, Reg


def floating(inst: Inst, mi: dict, regs, ftz: bool):
    op = mi["op"]
    if op in ("FADD_MODE", "FMUL_MODE", "FFMA_MODE", "DADD_MODE", "DMUL_MODE", "DFMA_MODE"):
        mode, = mi["imm"]
        name = op.removesuffix("_MODE")
        args = "$0, $1, $2, $3" if name.endswith("FMA") else "$0, $1, $2"
        if mode & 4:
            name += ".FTZ"
        name += (".RN", ".RM", ".RP", ".RZ")[mode & 3]
        if mode & 8:
            name += ".SAT"
        return replace(inst, text=f"{name} {args}")
    if op in ("HMNMX2", "HMNMX2_BF16", "FMNMX"):
        mode, = mi["imm"]
        name = "HMNMX2.BF16_V2" if op == "HMNMX2_BF16" else op
        if ftz and op == "FMNMX":
            name += ".FTZ"
        if mode & 2:
            name += ".NAN"
        guard = "!PT" if mode & 1 else "PT"
        return replace(inst, text=f"{name} $0, $1, $2, {guard}")
    if op.startswith("FRND"):
        (mode,) = mi["imm"]
        dtype = {"FRND16": "F16", "FRND16X2": "F16", "FRND32": "F32",
                 "FRND64": "F64", "FRND_BF16": "BF16", "FRND_BF16X2": "BF16"}[op]
        name = f"FRND.{dtype}." + ("ROUND", "FLOOR", "CEIL", "TRUNC")[mode]
        if ftz and op == "FRND32":
            name += ".FTZ"
        if op.endswith("X2"):
            high = inst.id + ".high"
            regs[high] = Reg("R")
            text = f"{name} $0, $2.H0; {name} $1, $2.H1; PRMT $0, $0, 0x5410, $1"
            return replace(inst, text=text, defs=inst.defs + (high,), early=True)
        return replace(inst, text=f"{name} $0, $1")
    # LOP3 table (A & ~B) | (C & B). Copy the sign bit even for NaNs.
    if op in ("COPYSIGN16", "COPYSIGN32"):
        mask = "0x80008000" if op == "COPYSIGN16" else "0x80000000"
        return replace(inst, text=f"LOP3.LUT $0, $1, {mask}, $2, 0xb8, !PT")
    if op == "COPYSIGN64":
        return replace(inst, text="MOV ${0:0}, ${1:0}; "
                       "LOP3.LUT ${0:1}, ${1:1}, 0x80000000, ${2:1}, 0xb8, !PT")
    return None
