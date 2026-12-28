"""Immediate forms for paired GPRs in sm_120 instruction templates."""
from __future__ import annotations

from dataclasses import replace

from .model import Inst
from .render import OPERAND

_WORD = (1 << 32) - 1


def _shift(inst: Inst, op: str, count: int) -> Inst:
    if count >= 64:
        return inst
    # Read the crossing source word before overwriting it. Aligned pairs
    # can alias exactly or be disjoint, so no early clobber is necessary.
    if count == 0:
        text = "MOV ${0:0}, ${1:0}; MOV ${0:1}, ${1:1}"
    elif op == "SHL64":
        if count < 32:
            text = (f"SHF.L.U64.HI ${{0:1}}, ${{1:0}}, {count:#x}, ${{1:1}}; "
                    f"SHF.L.U32 ${{0:0}}, ${{1:0}}, {count:#x}, RZ")
        else:
            text = ("MOV ${0:1}, ${1:0}" if count == 32 else
                    f"SHF.L.U32 ${{0:1}}, ${{1:0}}, {count-32:#x}, RZ")
            text += "; MOV ${0:0}, RZ"
    else:
        signed = op == "ASR64"
        mode = "S" if signed else "U"
        if count < 32:
            text = (f"SHF.R.{mode}64 ${{0:0}}, ${{1:0}}, {count:#x}, ${{1:1}}; "
                    f"SHF.R.{mode}32.HI ${{0:1}}, RZ, {count:#x}, ${{1:1}}")
        else:
            text = ("MOV ${0:0}, ${1:1}" if count == 32 else
                    f"SHF.R.{mode}32.HI ${{0:0}}, RZ, {count-32:#x}, ${{1:1}}")
            text += "; SHF.R.S32.HI ${0:1}, RZ, 31, ${1:1}" if signed else "; MOV ${0:1}, RZ"
    return replace(inst, text=text, uses=inst.uses[:1], early=False, copy=count == 0)


def _multiply(inst: Inst, bits: int) -> Inst:
    if bits and bits & (bits - 1) == 0:
        return _shift(inst, "SHL64", bits.bit_length() - 1)
    lo, hi = bits & _WORD, bits >> 32
    if lo:
        text = (f"IMAD.WIDE.U32 $0, ${{1:0}}, {lo:#x}, RZ; "
                f"IMAD ${{0:1}}, ${{1:1}}, {lo:#x}, ${{0:1}}")
        if hi:
            text += f"; IMAD ${{0:1}}, ${{1:0}}, {hi:#x}, ${{0:1}}"
    else:
        text = f"IMAD ${{0:1}}, ${{1:0}}, {hi:#x}, RZ; MOV ${{0:0}}, RZ"
    return replace(inst, text=text, uses=inst.uses[:1], early=bool(lo))


def _substitute(inst: Inst, slot: int, values: tuple[str, ...]) -> Inst:
    """Remove one whole source. Preserve word selectors on all other uses."""
    idx = len(inst.defs) + slot

    def operand(m):
        n = int(m[1] or m[2])
        if n == idx:
            return values[int(m[3] or 0)]
        if n < idx:
            return m[0]
        return f"${{{n-1}:{m[3]}}}" if m[3] else f"${n-1}"

    def update(text):
        return OPERAND.sub(operand, text)

    return replace(inst, text=update(inst.text), uses=inst.uses[:slot] + inst.uses[slot+1:],
                   alternatives=tuple(map(update, inst.alternatives)))


def fold_wide(inst: Inst, constants: dict[str, int]) -> Inst:
    op = inst.origin.partition(" ")[0].removesuffix("_MODE")
    if len(inst.uses) < 2:
        return inst
    a, b = inst.uses[:2]
    if (a in constants and b not in constants and
            op in ("IADD64", "UADDO64", "IMUL64", "LOP64", "DMUL", "DADD", "DFMA")):
        inst = replace(inst, uses=(b, a) + inst.uses[2:])
        b = a
    if op in ("DADD", "DSUB", "DMUL", "DFMA", "DSETP"):
        # A floating immediate contains exactly the upper word of the pair.
        for slot in range(1, len(inst.uses)):
            bits = constants.get(inst.uses[slot])
            if bits is None or bits & _WORD:
                continue
            if op == "DSUB":
                bits ^= 1 << 63
                inst = replace(inst, text=inst.text.replace("-$2", "$2"))
            return _substitute(inst, slot, (f"0f{bits >> 32:08X}",))
        return inst
    if b not in constants:
        return inst
    bits = constants[b]
    if op in ("SHL64", "SHR64", "ASR64"):
        return _shift(inst, op, bits)
    if op == "IMUL64":
        return _multiply(inst, bits)
    if op in ("ISETP64", "IMNMX64") and bits < (1 << 31):
        return _substitute(inst, 1, (hex(bits),))
    if op in ("IADD64", "UADDO64", "ISUB64", "LOP64", "LUT3_64"):
        if op == "ISUB64":
            # Add the full two's complement. The low carry now belongs to
            # addition, including when the low half of the constant is zero.
            bits = -bits & ((1 << 64) - 1)
            text = inst.text.replace("-${3:0}", "${3:0}").replace("~${3:1}", "${3:1}")
            inst = replace(inst, text=text)
        return _substitute(inst, 1, (hex(bits & _WORD), hex(bits >> 32)))
    return inst
