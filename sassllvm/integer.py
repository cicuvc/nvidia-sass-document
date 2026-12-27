"""Expand predicate and double-word integer operations."""
from __future__ import annotations

from .model import Inst, Reg


def _shift(op):
    # Both outputs read both source words. Early-clobber also protects the
    # amount when the low word of its pair happens to be the destination.
    mode = {"SHL64": "L.U64", "SHR64": "R.U64", "ASR64": "R.S64"}[op]
    return "; ".join(f"SHF.{mode}{hi} ${{0:{n}}}, ${{1:0}}, ${{2:0}}, ${{1:1}}"
                     for n, hi in enumerate(("", ".HI")))


def _predicate_ext(signed, wide):
    value = "0xffffffff" if signed else "1"
    if not wide:
        return f"SEL $0, RZ, {value}, !$1"
    high = "SEL ${0:1}, RZ, 0xffffffff, !$1" if signed else "MOV ${0:1}, RZ"
    return f"SEL ${{0:0}}, RZ, {value}, !$1; {high}"


def _lookup(op, uses, table):
    # The selector pads unused MIR operands with a duplicate of A.
    # A and C may change places for RF reuse. Keep the literal slot B.
    def template(positions, lut):
        def operand(pos, word=None):
            if pos >= len(inputs):
                return "PT" if op == "PLUT3" else "RZ"
            return f"${pos+1}" if word is None else f"${{{pos+1}:{word}}}"

        def args(word=None):
            return ", ".join(operand(pos, word) for pos in positions)

        if op == "PLUT3":
            return f"PLOP3.LUT $0, {args()}, {lut:#x}"
        if op == "LUT3_64":
            return "; ".join(f"LOP3.LUT ${{0:{i}}}, {args(i)}, {lut:#x}, !PT" for i in range(2))
        return f"LOP3.LUT $0, {args()}, {lut:#x}, !PT"

    inputs = tuple(dict.fromkeys(uses))
    text = template((0, 1, 2), table)
    variants = ()
    if len(inputs) == 3:
        swapped = sum(((table >> k) & 1) << ((k >> 2) | (k & 2) | ((k & 1) << 2))
                      for k in range(8))
        variants = (template((2, 1, 0), swapped),)
    return inputs, text, variants


def integer(inst: Inst, data, regs):
    """Return an updated immutable instruction, or None for other operation families."""
    from dataclasses import replace

    op = data["op"]
    imm = data.get("imm", ())
    if op in ("LUT3", "LUT3_64", "PLUT3"):
        uses, text, variants = _lookup(op, inst.uses, imm[0])
        return replace(inst, text=text, uses=uses, alternatives=variants)
    if op in ("IABS", "POPC", "BREV"):
        return replace(inst, text=f"{op} $0, $1")
    if op == "BSWAP":
        return replace(inst, text="PRMT $0, $1, 0x123, RZ")
    if op in ("FSHL", "FSHR", "ROTL", "ROTR"):
        # SASS's funnel is {Rc,Ra}. LLVM writes the high input first.
        left = op.endswith("L")
        mode = "L.W.U32.HI" if left else "R.W.U32"
        inputs = "$1, $2, $1" if op.startswith("ROT") else "$2, $3, $1"
        return replace(inst, text=f"SHF.{mode} $0, {inputs}")
    if op in ("IMNMX", "IMNMX64"):
        signed, minimum = imm
        fmt = ("S" if signed else "U") + ("64" if op == "IMNMX64" else "32")
        text = f"IMNMX.{fmt} $0, $1, $2, {'PT' if minimum else '!PT'}"
        if op == "IMNMX":
            return replace(inst, text="V" + text, alternatives=(text,))
        return replace(inst, text=text)
    if op in ("CLZ", "CTZ"):
        prefix, value = ("BREV $0, $1; ", "$0") if op == "CTZ" else ("", "$1")
        if imm[0]:
            return replace(inst, text=prefix + f"FLO.U32.SH $0, PT, {value}")
        # FLO.U32 returns -1 at zero, so 31 - FLO gives the defined 32.
        return replace(inst, text=prefix + f"FLO.U32 $0, PT, {value}; IADD $0, PT, -$0, 0x1f")
    if op in ("EXT_WORD", "EXT_PAIR"):
        bits, signed = imm
        suffix = "" if signed else ".U32"
        if op == "EXT_WORD":
            return replace(inst, text=f"SGXT{suffix} $0, $1, {bits:#x}")
        high = "SHF.R.S32.HI ${0:1}, RZ, 31, ${0:0}" if signed else "MOV ${0:1}, RZ"
        return replace(inst, text=f"SGXT{suffix} ${{0:0}}, $1, {bits:#x}; {high}")
    if op in ("ISETP", "ISETP64"):
        pred = data["cond"]
        cmp = pred.lstrip("us").upper()
        if op == "ISETP64":
            cmp += ".U64" if pred.startswith("u") else ".S64"
        elif pred.startswith("u"):
            cmp += ".U32"
        return replace(inst, text=f"ISETP.{cmp}.AND $0, PT, $1, $2, PT")
    if op == "UADDO64":
        carry = inst.id + ".low_carry"
        regs[carry] = Reg("P")
        text = ("IADD ${0:0}, $2, ${3:0}, ${4:0}; "
                "IADD.X ${0:1}, $1, ${3:1}, ${4:1}, $2")
        return replace(inst, text=text, defs=inst.defs + (carry,))
    if op in ("IADD64", "ISUB64"):
        # On subtraction the low word generates the no-borrow predicate.
        # The high add consumes it as +carry, so complement (do not negate) B.hi.
        carry = inst.id + ".carry"
        regs[carry] = Reg("P")
        lo, hi = ("-", "~") if op == "ISUB64" else ("", "")
        text = ("IADD ${0:0}, $1, ${2:0}, " + lo + "${3:0}; "
                "IADD.X ${0:1}, PT, ${2:1}, " + hi + "${3:1}, $1")
        return replace(inst, text=text, defs=inst.defs + (carry,))
    if op == "IMUL64":
        # The high x high term vanishes modulo 2^64.
        return replace(inst, text="IMAD.WIDE.U32 $0, ${1:0}, ${2:0}, RZ; "
                       "IMAD ${0:1}, ${1:1}, ${2:0}, ${0:1}; "
                       "IMAD ${0:1}, ${1:0}, ${2:1}, ${0:1}", early=True)
    if op in ("SHL64", "SHR64", "ASR64"):
        return replace(inst, text=_shift(op), early=True)
    if op == "LOP64":
        text = "; ".join(f"LOP3.LUT ${{0:{i}}}, ${{1:{i}}}, ${{2:{i}}}, RZ, {imm[0]:#x}, !PT"
                         for i in range(2))
        return replace(inst, text=text)
    if op == "PLOP3":
        return replace(inst, text=f"PLOP3.LUT $0, $1, $2, PT, {imm[0]:#x}")
    if op == "PSEL":
        return replace(inst, text="PLOP3.LUT $0, $1, $2, $3, 0xca")
    if op == "PIMM":
        return replace(inst, text=f"PLOP3.LUT $0, PT, PT, PT, {0xff if imm[0] else 0:#x}",
                       remat=True)
    if op in ("PEXT", "PEXT64"):
        return replace(inst, text=_predicate_ext(imm[0], op == "PEXT64"))
    if op in ("LSB", "LSB64"):
        value = "$1" if op == "LSB" else "${1:0}"
        return replace(inst, text=f"LOP3.LUT.POR $0, RZ, {value}, 0x1, RZ, 0xc0, !PT")
    return None
