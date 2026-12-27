"""Optional overlap of independent ALU work with known matrix or copy sites."""
from __future__ import annotations

from .model import Inst


INTERLEAVE = ("none", "matrix", "async", "all")
_MATRIX_FORMATS = {
    "HMMA.16816.F32.F16", "HMMA.16816.F32.BF16",
    *(f"IMMA.16832.{a}.{b}" for a in ("S8", "U8") for b in ("S8", "U8")),
    *(f"QMMA.16832.F32.{a}.{b}" for a in ("E4M3", "E5M2") for b in ("E4M3", "E5M2")),
}
_COPIES = {"LDGSTS.E.32", "LDGSTS.E.64", "LDGSTS.E.128", "LDGSTS.E.BYPASS.128"}
_WAITS = {f"DEPBAR.LE SB0, {n:#x}" for n in range(8)}


def staging_group(inst: Inst) -> str | None:
    """Only recognize single, unguarded templates from LLVM lowering.

    In particular, leave protected async copies with leading dummy LDS
    instructions anchored. Inline asm, ties, barriers and volatile or
    atomic memory operations always retain their ordinary constraints.
    """
    if (inst.effect != "fence" or inst.ties or inst.alternatives
            or ";" in inst.text or "\n" in inst.text):
        return None
    origin = inst.origin.partition(" ")[0]
    opcode = inst.text.partition(" ")[0]
    if origin in ("MMA", "MMA_ZERO") and opcode in _MATRIX_FORMATS:
        return "matrix"
    if origin[:-1] in ("MATRIX_LOAD", "MATRIX_STORE") and origin[-1] in "124":
        family = "LDSM" if origin.startswith("MATRIX_LOAD") else "STSM"
        if opcode in (f"{family}.16.M88.{origin[-1]}", f"{family}.16.MT88.{origin[-1]}"):
            return "matrix"
    if ((origin == "CP_ASYNC" and opcode in _COPIES)
            or (origin == "CP_ASYNC_Z" and opcode.endswith(".ZFILL") and opcode[:-6] in _COPIES)
            or (origin == "CP_COMMIT" and inst.text == "LDGDEPBAR")
            or (origin == "CP_WAIT" and inst.text in _WAITS)):
        return "async"
    return None


def enabled_group(inst: Inst, interleave: str) -> str | None:
    if interleave != "none" and (group := staging_group(inst)):
        return group if interleave in ("all", group) else None
    return None
