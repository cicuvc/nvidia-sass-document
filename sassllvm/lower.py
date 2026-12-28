"""Expand selected target pseudos and eliminate PHIs before allocation."""
from __future__ import annotations

from collections import defaultdict

from .atomic import atomic, ordered, strong
from .constraints import source_constraints
from .conversions import conversion
from .floatops import floating
from .integer import integer
from .model import Block, Inst, Kernel, Reg
from .staging import COPY_OPS, async_copy, displacement, protected_copies

# Alternatives have the same operand, arithmetic and side effect contract.
_SIMPLE = {
    "IADD3": ("IADD3 $0, $1, $2, $3", "IADD3 $0, $3, $2, $1"),
    "IADD": ("IADD $0, PT, $1, $2", "IMAD $0, $1, 0x1, $2", "IADD3 $0, $1, $2, RZ"),
    "ISUB": ("IADD $0, PT, $1, -$2", "IADD3 $0, $1, -$2, RZ"),
    "UADDO": ("IADD $0, $1, $2, $3",),
    "SMULH": ("IMAD.HI $0, $1, $2, RZ", "IMAD.HI $0, $2, $1, RZ"),
    "UMULH": ("IMAD.HI.U32 $0, $1, $2, RZ", "IMAD.HI.U32 $0, $2, $1, RZ"),
    "IMAD_WIDE_REG": ("IMAD.WIDE.U32 $0, $1, $2, $3", "IMAD.WIDE.U32 $0, $2, $1, $3"),
    "IMUL": ("IMAD $0, $1, $2, RZ", "IMAD $0, $2, $1, RZ"),
    "IMAD": ("IMAD $0, $1, $2, $3", "IMAD $0, $2, $1, $3"),
    "HADD2": ("HADD2 $0, $1, $2",),
    "HSUB2": ("HADD2 $0, $1, -$2",),
    "HMUL2": ("HMUL2 $0, $1, $2",),
    "HADD2_BF16": ("HADD2.BF16_V2 $0, $1, $2",),
    "HSUB2_BF16": ("HADD2.BF16_V2 $0, $1, -$2",),
    "HMUL2_BF16": ("HMUL2.BF16_V2 $0, $1, $2",),
    "HFMA2_BF16": ("HFMA2.BF16_V2 $0, $1, $2, $3",),
    "HFMA2": ("HFMA2 $0, $1, $2, $3",),
    "HNEG2": ("LOP3.LUT $0, $1, 0x80008000, RZ, 0x3c, !PT",),
    "HABS2": ("LOP3.LUT $0, $1, 0x7fff7fff, RZ, 0xc0, !PT",),
    "F2H2": ("F2FP.F16.F32.PACK_AB $0, $2, $1",),
    "FADD": ("FADD $0, $1, $2",),
    "FSUB": ("FADD $0, $1, -$2",),
    "FMUL": ("FMUL $0, $1, $2",),
    "FFMA": ("FFMA $0, $1, $2, $3",),
    "RCP64H": ("MUFU.RCP64H ${0:1}, ${1:1}; MOV ${0:0}, RZ",),
    "RSQ64H": ("MUFU.RSQ64H ${0:1}, ${1:1}; MOV ${0:0}, RZ",),
    **{f"MUFU_{name}": (f"MUFU.{name} $0, $1",)
       for name in ("RSQ", "SQRT", "RCP", "EX2", "LG2", "TANH")},
    "FMUL_FTZ": ("FMUL.FTZ $0, $1, $2",),
    "FMUL_IEEE": ("FMUL $0, $1, $2",),
    "DADD": ("DADD $0, $1, $2",),
    "DSUB": ("DADD $0, $1, -$2",),
    "DMUL": ("DMUL $0, $1, $2",),
    "DFMA": ("DFMA $0, $1, $2, $3",),
    "FABS": ("LOP3.LUT $0, $1, 0x7fffffff, RZ, 0xc0, !PT",),
    "DABS": ("MOV ${0:0}, ${1:0}; LOP3.LUT ${0:1}, ${1:1}, 0x7fffffff, RZ, 0xc0, !PT",),
    "DNEG": ("MOV ${0:0}, ${1:0}; LOP3.LUT ${0:1}, ${1:1}, 0x80000000, RZ, 0x3c, !PT",),
    "SEL64": ("SEL ${0:0}, ${2:0}, ${3:0}, $1; SEL ${0:1}, ${2:1}, ${3:1}, $1",),
    "FNEG": ("LOP3.LUT $0, $1, 0x80000000, RZ, 0x3c, !PT",),
    "SHL": ("SHF.L.U32 $0, $1, $2, RZ",),
    "SHR": ("SHF.R.U32.HI $0, RZ, $2, $1",),
    "ASR": ("SHF.R.S32.HI $0, RZ, $2, $1",),
    "SEL": ("SEL $0, $2, $3, $1",),
    "TRUNC": ("MOV $0, ${1:0}",),
    "ZEXT": ("MOV ${0:0}, $1; MOV ${0:1}, RZ",),
    "SEXT": ("MOV ${0:0}, $1; SHF.R.S32.HI ${0:1}, RZ, 31, $1",),
}
_FLOAT_COND = {
    "oeq": "EQ", "one": "NE", "olt": "LT", "ole": "LE", "ogt": "GT", "oge": "GE",
    "ueq": "EQU", "une": "NEU", "ult": "LTU", "ule": "LEU", "ugt": "GTU", "uge": "GEU",
    "ord": "NUM", "uno": "NAN", "true": "T", "false": "F",
}


def _copy(site, dst, src, regs, origin="PHI"):
    reg, other = regs[dst], regs[src]
    if reg != other and (reg.width != other.width or {reg.file, other.file} != {"R", "UR"}):
        raise ValueError(f"{site}: copy between different register classes")
    if reg.file == "P":
        text = "PLOP3.LUT $0, $1, PT, PT, 0xf0"
    else:
        op = "MOV" if reg.file == "R" else "R2UR" if other.file == "R" else "UMOV"
        if reg.width == 1:
            text = op + " $0, $1"
        else:
            text = "; ".join(f"{op} ${{0:{w}}}, ${{1:{w}}}" for w in range(reg.width))
    if reg != other:
        # Explicit inline bank boundaries cannot be coalesced or moved
        # outside the active execution group that performs the transfer.
        return Inst(site, text, (dst,), (src,), origin=origin, effect="fence")
    return Inst(site, text, (dst,), (src,), origin=origin, copy=True)


def _sreg(name):
    reg = name.removeprefix("llvm.nvvm.read.ptx.sreg.")
    family, _, axis = reg.partition(".")
    if family in ("ntid", "nctaid"):
        # sm_120 launch ABI: block dimensions and grid dimensions in c[0].
        offset = (0x360 if family == "ntid" else 0x370) + "xyz".index(axis) * 4
        return f"LDC $0, c[0x0][{offset:#x}]"
    if family == "lanemask":
        return f"S2R $0, SR_{axis.upper()}MASK"
    if reg == "smid":
        return "S2R $0, SR_VIRTUALSMID"
    if reg in ("warpid", "nwarpid"):
        # The second byte is the resident warp slot or the slot count.
        sr = "SR_VIRTID" if reg == "warpid" else "SR_VIRTCFG"
        return f"S2R $0, {sr}; PRMT $0, $0, 0x4441, RZ"
    if reg in ("clock", "clock64", "globaltimer", "globaltimer.lo"):
        sz = ".32" if reg in ("clock", "globaltimer.lo") else ""
        sr = "SR_CLOCKLO" if reg.startswith("clock") else "SR_GLOBALTIMERLO"
        return f"CS2R{sz} $0, {sr}"
    return f"S2R $0, SR_{reg.upper()}"


def _expand(site, mi, regs, ftz=False, protect=False, private_bytes=0):
    op = mi["op"]
    defs, uses = tuple(mi["defs"]), tuple(mi["uses"])
    imm = mi.get("imm", ())
    origin = op if "line" not in mi else f"{op} line {mi['line']}"

    def make(text, **kwargs):
        if ftz and op in ("FADD", "FSUB", "FMUL", "FFMA", "FSETP"):
            text = text.replace(" ", ".FTZ ", 1)
        return Inst(site, text, defs, uses, origin=origin, flags=mi.get("flags", 0), **kwargs)

    if op in _SIMPLE:
        text, *variants = _SIMPLE[op]
        yield make(text, alternatives=tuple(variants))
    elif op in ("LDC", "LDC64", "LDC16", "LDC8"):
        suffix = {"LDC": "", "LDC64": ".64", "LDC8": ".U8", "LDC16": ".U16"}[op]
        yield make(f"LDC{suffix} $0, #param(arg{imm[0]})", remat=True)
    elif op.startswith(("LOCAL_LOAD", "LOCAL_STORE")):
        load = op.startswith("LOCAL_LOAD")
        sign = "S" if "_SIGNED_" in op else "U"
        suffix = {1: f".{sign}8", 2: f".{sign}16", 4: "", 8: ".64", 16: ".128"}[mi["bytes"]]
        name = ("LDL" if load else "STL") + suffix
        # Operands are relative to the private area, immediately below
        # the launch ABI stack top. Spill slots lie below both.
        base = "$1+$2" if op.endswith("_REG") else "$1"
        addr = f"[{base}{displacement((imm[0] - private_bytes,), 0)}]"
        uses += ("frame.sp",)
        effect = "fence" if mi["volatile"] else ("load" if load else "store")
        args = f"$0, {addr}" if load else f"{addr}, $0"
        yield make(f"{name} {args}", effect=effect)
    elif op.startswith("LDC3_"):
        size = mi["bytes"]
        sign = "S" if "_SIGNED_" in op else "U"
        suffix = {1: f".{sign}8", 2: f".{sign}16", 4: "", 8: ".64"}[size]
        index = f"{imm[0]:#x}"
        if uses:
            reg = "${1:0}" if op.endswith("_A64") else "$1"
            index = reg + displacement(imm, 0)
        effect = "fence" if mi["volatile"] else "load"
        yield make(f"LDC{suffix} $0, c[0x3][{index}]", effect=effect)
    elif op in ("OBSERVE32", "OBSERVE64"):
        yield make(_sreg(mi["sreg"]), effect="fence")
    elif op == "S2R":
        yield make(_sreg(mi["sreg"]), remat=True)
    elif op == "MOV32I":
        word = imm[0] & 0xffffffff
        yield make(f"MOV32I $0, {word:#x}", remat=True, literal=word)
    elif op == "MOV64I":
        yield make("; ".join(f"MOV32I ${{0:{n}}}, {(imm[0] >> (32*n)) & 0xffffffff:#x}"
                             for n in range(2)), remat=True, literal=imm[0] & 0xffffffffffffffff)
    elif op in ("WORD2", "WORD4"):
        yield make(f"MOV $0, ${{1:{imm[0]}}}", word_copies=((0, 0, 0, imm[0]),))
    elif op in ("PACK2", "PACK4"):
        parts = range(len(uses))
        text = "; ".join(f"MOV ${{0:{w}}}, ${w+1}" for w in parts)
        yield make(text, early=True, word_copies=tuple((0, w, w, 0) for w in parts))
    elif op == "H2F":
        yield make(f"F2F.F32.F16 $0, $1.H{imm[0]}")
    elif op == "PRMT":
        yield make(f"PRMT $0, $1, {imm[0]:#x}, $2")
    elif op == "LOP3":
        yield make(f"LOP3.LUT $0, $1, $2, RZ, {imm[0]:#x}, !PT")
    elif op == "IMUL_IMM":
        yield make(f"IMAD $0, $1, {imm[0] & 0xffffffff:#x}, RZ")
    elif op == "IMAD_WIDE":
        scale, signed = imm
        suffix = "" if signed else ".U32"
        yield make(f"IMAD.WIDE{suffix} $0, $1, {scale:#x}, $2")
    elif op == "BF2F_PAIR":
        mode = ".FTZ" if ftz else ""
        yield make("; ".join(f"F2F.F32.BF16{mode} ${{0:{n}}}, $1.H{n}" for n in range(2)),
                   early=True)
    elif op in ("F2BF_PAIR", "F2BF_TWO"):
        # F2FP takes the high half first. LLVM element zero is low, while
        # the NVVM pack intrinsic already passes the high operand first.
        hi, lo = ("${1:1}", "${1:0}") if op == "F2BF_PAIR" else ("$1", "$2")
        if ftz:
            scratch = site + ".high"
            regs[scratch] = Reg("R")
            defs += (scratch,)
            hi, lo = ("${2:1}", "${2:0}") if op == "F2BF_PAIR" else ("$2", "$3")
            yield make(f"F2F.BF16.F32.FTZ $0, {lo}; F2F.BF16.F32.FTZ $1, {hi}; "
                       "PRMT $0, $0, 0x5410, $1", early=True)
        else:
            yield make(f"F2FP.BF16.F32.PACK_AB $0, {hi}, {lo}")
    elif op.startswith(("F2F_", "I2F_", "F2I_", "BF2F_", "F2BF_", "BF2I_", "I2BF_")):
        text, *variants = conversion(op, imm, ftz)
        yield make(text, alternatives=tuple(variants))
    elif op in ("FSETP", "DSETP", "HSETP2", "HSETP2_BF16"):
        cond = _FLOAT_COND.get(mi["cond"])
        if cond is None:
            raise ValueError(f"{site}: unsupported floating comparison {mi['cond']}")
        name = "HSETP2.BF16_V2" if op == "HSETP2_BF16" else op
        yield make(f"{name}.{cond}.AND $0, PT, $1, $2, PT")
    elif op == "MEMBAR" or "atomic_op" in mi:
        yield make(atomic(mi, ftz), effect="fence")
    elif op.startswith(("LDG", "STG", "LDS", "STS")):
        size = op[3:].removesuffix("_A64")
        if mi.get("bytes") in (1, 2):
            size = ("S" if size == "_SIGNED" else "U") + str(mi["bytes"] * 8)
        suffix = f".{size}" if size else ""
        load = op.startswith("LD")
        offset = displacement(imm, 0)
        if op[2] == "G":
            address = f"desc[$2][$1{offset}]"
            uses += ("desc",)
            suffix = ".E" + suffix
            if "ordering" in mi:
                suffix += strong(mi["scope"])
        else:
            addr = "${1:0}" if op.endswith("_A64") else "$1"
            address = f"[{addr}{offset}]"
        args = f"$0, {address}" if load else f"{address}, $0"
        effect = "fence" if mi["volatile"] else ("load" if load else "store")
        text = f"{op[:3]}{suffix} {args}"
        if "ordering" in mi:
            text, effect = ordered(mi, text), "fence"
        yield make(text, effect=effect)
    elif op in COPY_OPS:
        uses += ("desc",)
        yield make(async_copy(op, imm, protect), effect="fence")
    elif op == "CP_COMMIT":
        yield make("LDGDEPBAR", effect="fence")
    elif op == "CP_WAIT":
        # Bare commits share one logical stream. The threshold operand
        # names that stream when the physical scheduler binds its claims.
        yield make(f"DEPBAR.LE SB0, {imm[0]:#x}", effect="fence")
    elif op.startswith("MATRIX_LOAD"):
        mode = "MT88" if imm[0] else "M88"
        yield make(f"LDSM.16.{mode}.{op[-1]} $0, [$1{displacement(imm, 1)}]", effect="fence")
    elif op.startswith("MATRIX_STORE"):
        mode = "MT88" if imm[0] else "M88"
        yield make(f"STSM.16.{mode}.{op[-1]} [$0{displacement(imm, 1)}], $1", effect="fence")
    elif op in ("MMA", "MMA_ZERO"):
        from .warp import matrix
        text = matrix(mi["intrinsic"])
        yield make(text.replace("$3", "RZ") if op == "MMA_ZERO" else text, effect="fence")
    elif op in ("SHFL", "SHFL_P", "VOTE", "BALLOT", "ACTIVE_MASK", "REDUX", "WARPSYNC") or op.startswith("MATCH_"):
        from .warp import warp
        yield from warp(make(""), mi, regs)
    elif op == "BAR_SYNC":
        yield make(f"BAR.SYNC {imm[0]:#x}", effect="fence")
    elif op in ("BAR_POPC", "BAR_AND", "BAR_OR"):
        target = "$0" if op == "BAR_POPC" else "RZ, $0"
        yield make(f"BAR.RED.{op[4:]} {imm[0]:#x}, $1; B2R.RESULT {target}", effect="fence")
    elif op == "COPY":
        yield _copy(site, defs[0], uses[0], regs, origin="inline boundary")
    elif op == "INLINEASM":
        from .inline import expand_inline
        yield from expand_inline(site, mi, regs)
    elif op == "BRA_P":
        yield make(f"@{'!' if mi.get('invert') else ''}$0 BRA #label({mi['targets'][0]})",
                   effect="branch")
    elif op == "BRA":
        yield make(f"BRA #label({mi['targets'][0]})", effect="branch")
    elif op == "EXIT":
        yield make("EXIT", effect="branch")
    elif expanded := floating(make(""), mi, regs, ftz):
        yield expanded
    elif expanded := integer(make(""), mi, regs):
        yield expanded
    else:
        raise ValueError(f"{site}: cannot expand selected opcode {op}")


def _fallthrough(branches, following):
    if len(branches) == 2:
        test, jump = branches
        if test["op"] == "BRA_P" and jump["op"] == "BRA" and test["targets"] == [following]:
            return [dict(test, invert=True, targets=jump["targets"])]
    if branches and branches[-1]["op"] == "BRA" and branches[-1]["targets"] == [following]:
        return branches[:-1]
    return branches


def lower(data: dict) -> Kernel:
    if data.get("schema") != 1 or data.get("arch") != "sm_120":
        raise ValueError("expected sass-llc sm_120 selected MIR schema 1")
    files = data.get("files", {})
    regs = {v: Reg("P") if bits == 1 else Reg(files.get(v, "R"), bits // 32)
            for v, bits in data["regs"].items()}
    blocks = data["blocks"]
    protected = protected_copies(blocks)
    # One distinct incoming temporary per PHI. All predecessor snapshots
    # precede all destination writes, including swaps on loop backedges.
    copies = defaultdict(list)
    starts = defaultdict(list)
    private_bytes = 0
    need_desc = False
    for b in blocks:
        for mi in b["instructions"]:
            if mi["op"].startswith(("LDG", "STG", "CP_ASYNC")):
                need_desc = True
            if mi["op"].startswith(("LOCAL_LOAD", "LOCAL_STORE")):
                private_bytes = data["private_bytes"]
            if mi["op"] != "PHI":
                continue
            dst, = mi["defs"]
            tmp = dst + ".in"
            regs[tmp] = regs[dst]
            for pred, src in zip(mi["targets"], mi["uses"], strict=True):
                copies[pred].append(_copy(f"{pred}.{tmp}", tmp, src, regs))
            starts[b["id"]].append(_copy(f"{b['id']}.{dst}", dst, tmp, regs))
    if private_bytes:
        regs["frame.sp"] = Reg("UR")
        starts[blocks[0]["id"]].insert(0, Inst(
            "frame.sp", "LDCU $0, c[0x0][0x37c]", ("frame.sp",), origin="private stack top"))
    if need_desc:
        regs["desc"] = Reg("UR", 2)
        starts[blocks[0]["id"]].insert(0, Inst(
            "desc", "LDCU.64 $0, #spec_const(SLOT_DEFAULT_CDESC)",
            ("desc",), remat=True, origin="default global descriptor"))

    result = []
    for n, b in enumerate(blocks):
        bid = b["id"]
        instructions = starts[bid]
        branches = []
        for index, mi in enumerate(b["instructions"]):
            if mi["op"] in ("BRA_P", "BRA", "EXIT"):
                branches.append(mi)
            elif mi["op"] != "PHI":
                instructions.extend(_expand(f"{bid}.{index}", mi, regs, data.get("ftz", False),
                                            protect=(bid, index) in protected, private_bytes=private_bytes))
        instructions.extend(copies[bid])
        following = blocks[n + 1]["id"] if n + 1 < len(blocks) else None
        for i, mi in enumerate(_fallthrough(branches, following)):
            instructions.extend(_expand(f"{bid}.term{i}", mi, regs))
        if not instructions:
            instructions.append(Inst(bid + ".nop", "NOP"))
        result.append(Block(bid, tuple(instructions), tuple(b["successors"])))
    params = tuple((f"arg{i}", size) for i, size in enumerate(data["params"]))
    pins, reserved, aliases = source_constraints(data, regs)
    return Kernel(data["name"], params, regs, tuple(result), shared=data.get("shared", 0), pins=pins,
                  reserved=reserved, aliases=aliases, constant3=data.get("constant3", ""),
                  private_bytes=private_bytes,
                  pointer_params=tuple(data["pointer_params"]) if "pointer_params" in data else None)
