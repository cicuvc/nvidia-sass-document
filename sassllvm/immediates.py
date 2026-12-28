"""Choose encodable immediate forms before ordering and physical allocation."""
from __future__ import annotations

from dataclasses import replace

from .model import Inst, Kernel
from .render import OPERAND
from .wide_immediates import fold_wide
from .zero_pairs import select_zero

# Indices in the uses tuple, in preference order. Only one nonzero literal
# fits a SASS arithmetic instruction. RZ can fill any ordinary GPR source.
_SLOTS = {
    "FSHL": (2,), "FSHR": (2,), "ROTL": (1,), "ROTR": (1,), "IMNMX": (1,),
    "SHFL": (1, 2), "SHFL_P": (1, 2),
    "UMULH": (1,), "SMULH": (1,), "IMAD_WIDE_REG": (1,), "UADDO": (1,),
    "LUT3": (1,), "IADD3": (1,),
    "IADD": (1,), "ISUB": (1,), "IMUL": (1,), "IMAD": (1, 2),
    "FADD": (1,), "FSUB": (1,), "FMUL": (1,), "FFMA": (1, 2),
    "ISETP": (1,), "FSETP": (1,), "LOP3": (1,),
    "SHL": (1,), "SHR": (1,), "ASR": (1,), "SEL": (2,),
}


def _fold(inst: Inst, constants: dict[str, int]) -> Inst:
    op = inst.origin.split(" ", 1)[0].removesuffix("_MODE")
    if op in ("FMUL_IEEE", "FMUL_FTZ"):
        op = "FMUL"
    if op not in _SLOTS or not any(v in constants for v in inst.uses):
        return inst
    uses = list(inst.uses)
    text = inst.text
    # A constant in the register-only first source can commute with B
    # on integer sum/product. Keep FP operands in their original order.
    commutative = ("IADD", "IMUL", "IMAD", "LOP3", "UMULH", "SMULH", "IMAD_WIDE_REG", "UADDO")
    if op in commutative and uses[0] in constants and uses[1] not in constants:
        uses[0], uses[1] = uses[1], uses[0]
    if op == "SEL" and uses[1] in constants and constants.get(uses[1]) and not constants.get(uses[2]):
        uses[1], uses[2] = uses[2], uses[1]
        text = "SEL $0, $2, $3, !$1"
    replacements = {i: "RZ" for i, v in enumerate(uses) if constants.get(v) == 0}
    for slot in _SLOTS[op]:
        if slot >= len(uses) or slot in replacements or uses[slot] not in constants:
            continue
        bits = constants[uses[slot]]
        if op in ("SHFL", "SHFL_P"):
            # Independent b and c immediate fields. LLVM uses the low
            # five bits of b and two five-bit segment fields in c.
            replacements[slot] = hex(bits & (31 if slot == 1 else 0x1f1f))
            continue
        if op in ("FSHL", "FSHR", "ROTL", "ROTR"):
            bits &= 31
        if op in ("SHL", "SHR", "ASR") and bits >= 32:
            continue
        if op in ("ISUB", "FSUB"):
            # The immediate field encodes the addend with its final sign.
            bits = (-bits & 0xffffffff) if op == "ISUB" else bits ^ 0x80000000
            text = text.replace("-$2", "$2")
        floating = op in ("FADD", "FSUB", "FMUL", "FFMA", "FSETP")
        replacements[slot] = f"0f{bits:08X}" if floating else hex(bits)
        break
    if not replacements:
        return inst

    # Keep only alternate forms whose literal lands in an encodable slot.
    variants = inst.alternatives
    if op in ("IMUL", "IMAD", "UMULH", "SMULH", "IMAD_WIDE_REG") and replacements.get(1, "RZ") != "RZ":
        variants = ()
    if op == "IADD" and replacements.get(1, "RZ") != "RZ":
        variants = tuple(v for v in variants if v.startswith("IADD3 "))
    if op == "ISUB" and replacements.get(1, "RZ") != "RZ":
        variants = ()
    operands = [f"${i}" for i in range(len(inst.defs))]
    remaining = []
    for n, value in enumerate(uses):
        if n in replacements:
            operands.append(replacements[n])
        else:
            operands.append(f"${len(inst.defs) + len(remaining)}")
            remaining.append(value)

    def apply(template):
        return OPERAND.sub(lambda m: operands[int(m[1])], template)

    return replace(inst, text=apply(text), alternatives=tuple(map(apply, variants)),
                   uses=tuple(remaining))


def fold_immediates(kernel: Kernel, *, zero_pairs: bool = False) -> Kernel:
    """Drop a materialization only when every use, including PHI copies, folded."""
    pinned = dict(kernel.pins)
    constants, wide = {}, {}
    for i in kernel.instructions:
        if i.literal is not None and i.defs[0] not in pinned:
            dest = i.defs[0]
            (wide if kernel.regs[dest].width == 2 else constants)[dest] = i.literal
    if not constants and not wide:
        return kernel

    def fold(i):
        if zero_pairs:
            i = select_zero(i, constants, wide)
        if wide and any(v in wide for v in i.uses):
            i = fold_wide(i, wide)
        return _fold(i, constants)

    blocks = [replace(b, instructions=tuple(map(fold, b.instructions))) for b in kernel.blocks]
    live = {v for b in blocks for i in b.instructions for v in i.uses}
    dead = (constants.keys() | wide.keys()) - live
    return replace(kernel, regs={v: r for v, r in kernel.regs.items() if v not in dead},
                   blocks=tuple(replace(b, instructions=tuple(
                       i for i in b.instructions if not dead.intersection(i.defs)
                   )) for b in blocks))
