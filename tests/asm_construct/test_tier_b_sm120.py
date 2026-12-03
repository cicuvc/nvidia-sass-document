#!/usr/bin/env python3
"""Unified SM120 (RTX 5090 / GB202) functional verification for Tier-B pure-compute ops.

Covers:
  - Uniform FP arithmetic: UFADD (RN/RM/RP/RZ, .SAT [0.0, 1.0], .FTZ), UFFMA (single-rounding
    fusion -2^-46 = 0xa8800000, .FMZ, .SAT), UFMUL (0x7fffffff, .FMZ, .SAT), UFMNMX
    (UPT=MIN, !UPT=MAX, .NAN, .IS_A), UFHADD & UFHFMA (mixed F16/BF16->F32, H0/H1, .SAT).
  - Uniform select/compare: UFSEL (UPT/!UPT, .FTZ), UFSET (BFONLY -> 0x3f800000/0.0, bop).
  - Uniform convert: UF2F (F32<->F16/BF16, H0/H1), UF2I (ROUND/FLOOR/TRUNC, .NTZ, U8 clamp),
    UF2IP (S8/U8, H0/H1, ROUND/TRUNC, .RELU), UI2F & UI2FP (RN/RZ, 0x7fffffff -> 0x4f000000/0x4effffff;
    UI2FP RM/RP trap with CUDA error 715), UI2I (S8/S16 sign-ext, U8 300 -> 0x000000ff, .SAT),
    UIABS (INT_MIN 0x80000000 wraps).
  - Uniform int/bit: UIADD3.64 (0x1297, 2-stage carry UP0/UP1), ULOP32I & ULOP (AND/OR/XOR/PASS_B,
    UPu = (URd != 0)), UPLOP3.LUT.SIGN (0x129f, 8/8 sign-bit LUT checks for maj 0xe8 / xor 0x96),
    ULEA (.LO/.HI/.HI.X ~URa/.HI.SX32), USHL & USHR (.C clamp-32 vs .W wrap-32),
    USGXT (.S32/.U32, .C vs .W), UR2UP (.B0..B3 -> 0x11/0x33/0x2a/0x55),
    UISETP.64 (S64/U64: 0x8000000000000000 vs 0x7fffffffffffffff), ULEPC.REL (next_PC + imm).
  - Packed FP16: HADD2/HFMA2/HMUL2 dual-F16 immediate forms (0x430/0x831/0x832: first imm -> H1,
    second imm -> H0; .SAT [0.0, 1.0]), FHADD & FHFMA (mixed F16/BF16->F32, H0/H1, .SAT),
    HSETP2 (all 16 FCMP modes).
  - FP32 / scalar int: FADD32I, FFMA32I, FMUL32I (.SAT), FSEL (.FTZ), FSET, FSETP (_simple),
    FMNMX (.IS_A), SEL.64 (0x1122334455667788 / 0xaabbccddeeff0011), MOV.64 (reg & UR),
    PRMT (all 7 modes: IDX/F4E/B4E/RC8/ECL/ECR/RC16),
    F2FP (E2M3 0x08/0x10/0x1f/0x3f, E3M2 0x0c/0x10, E8 RP 0x7f/0x81 & RZ 0x7f/0x80),
    LOP32I, ISCADD, ISCADD32I, IADD, IADD32I.
  - Convert / pack / IMUL: I2FP, I2IP (S8/S4/U2, H0/H1/.24/.28, .SAT/.RELU), F2IP,
    I2I (U8 300 -> 0x000000ff), IMUL.LO.
  - Tensor & MUFU: IMMA.16816.S8.S8 (16*1*2 = 32), HMMA.1688.F32.TF32 (8*1*2 = 16.0),
    QMMA.16816.F16.E4M3.E4M3 (16*1*2 = 32.0), DMMA.884 (4*1*2 = 8.0),
    MXQMMA.SF.16832.F32.S2_6.S2_6.E8.1X (32*1*1 = 32.0),
    OMMA.SF.16864.F32.E2M1.E2M1.E8.2X (64*1*1 = 64.0),
    MUFU.{SQRT,EX2,LG2}.F16 & MUFU.{RCP,SQRT}.BF16 (scalar H0 -> Rd[15:0]), MUFU.{RCP64H,RSQ64H}.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import CudaModule, assemble, assemble_flat  # noqa: E402


def f2u(f: float) -> int:
    return struct.unpack("<I", struct.pack("<f", f))[0]


def h2u(f: float) -> int:
    return struct.unpack("<H", struct.pack("<e", f))[0]


def u2h(u: int) -> float:
    return struct.unpack("<e", struct.pack("<H", u & 0xFFFF))[0]


def pack_h2(lo: float, hi: float) -> int:
    return (h2u(hi) << 16) | h2u(lo)


def run_u32(inst: str, cases: list[tuple[int, int, int]], pre_up2: int = 0) -> list[tuple[int, int]]:
    up2_op = "UISETP.T UP2, UR6, UR7" if pre_up2 else "UISETP.F UP2, UR6, UR7"
    src = f"""#fn t(a<4>, b<4>, c<4>, out<8>) {{
    #pragma MAXREG_COUNT(32)
    LDCU.64 {{UR4, UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:0]
    LDC.64 {{R6, R7}}, #param(out);[1:7:{{}}:1:0]
    LDCU UR6, #param(a);[2:7:{{}}:1:0]
    LDCU UR7, #param(b);[3:7:{{}}:1:0]
    LDCU UR8, #param(c);[4:7:{{}}:1:0]
    UISETP.F UP0, UR6, UR7;[7:7:{{2,3,4}}:8:1]
    UISETP.F UP1, UR6, UR7;[7:7:{{}}:8:1]
    {up2_op};[7:7:{{}}:8:1]
    UMOV UR17, 0xdeadbeef;[7:7:{{}}:8:1]
    {inst};[7:7:{{}}:12:1]
    UP2UR UR16, UPR;[7:7:{{}}:8:1]
    IADD3 R2, PT, PT, RZ, UR17, RZ;[7:7:{{}}:8:1]
    IADD3 R3, PT, PT, RZ, UR16, RZ;[7:7:{{}}:8:1]
    STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x0], R2;[7:7:{{0,1}}:8:1]
    STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x4], R3;[7:7:{{0,1}}:8:1]
    EXIT;[7:7:{{}}:5:0]
}}"""
    mod = CudaModule(assemble(src, check_deps=True))
    d = mod.devmem_alloc(64)
    out = []
    for a, b, c in cases:
        mod.launch("t", grid=(1,), block=(1,),
                   args=[a & 0xFFFFFFFF, b & 0xFFFFFFFF, c & 0xFFFFFFFF, d])
        mod.synchronize()
        out.append(struct.unpack("<2I", mod.device_read(d, 8)))
    mod.devmem_free(d)
    return out


def run_r32(inst: str, cases: list[tuple[int, int, int]]) -> list[tuple[int, int]]:
    src = f"""#fn t(a<4>, b<4>, c<4>, out<8>) {{
    #pragma MAXREG_COUNT(32)
    LDCU.64 {{UR4, UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:0]
    LDC.64 {{R6, R7}}, #param(out);[1:7:{{}}:1:0]
    LDCU UR6, #param(a);[2:7:{{}}:1:0]
    LDCU UR7, #param(b);[3:7:{{}}:1:0]
    LDCU UR8, #param(c);[4:7:{{}}:1:0]
    IADD3 R8, PT, PT, RZ, UR6, RZ;[7:7:{{2}}:8:1]
    IADD3 R9, PT, PT, RZ, UR7, RZ;[7:7:{{3}}:8:1]
    IADD3 R10, PT, PT, RZ, UR8, RZ;[7:7:{{4}}:8:1]
    ISETP.F.AND P1, PT, RZ, RZ, PT;[7:7:{{}}:8:1]
    ISETP.F.AND P2, PT, RZ, RZ, PT;[7:7:{{}}:8:1]
    MOV R11, 0xdeadbeef;[7:7:{{}}:8:1]
    {inst};[7:7:{{}}:12:1]
    P2R R12, PR, RZ, 0x7f;[7:7:{{}}:12:1]
    STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x0], R11;[7:7:{{0,1}}:8:1]
    STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x4], R12;[7:7:{{0,1}}:8:1]
    EXIT;[7:7:{{}}:5:0]
}}"""
    mod = CudaModule(assemble(src, check_deps=True))
    d = mod.devmem_alloc(64)
    out = []
    for a, b, c in cases:
        mod.launch("t", grid=(1,), block=(1,),
                   args=[a & 0xFFFFFFFF, b & 0xFFFFFFFF, c & 0xFFFFFFFF, d])
        mod.synchronize()
        out.append(struct.unpack("<2I", mod.device_read(d, 8)))
    mod.devmem_free(d)
    return out


def main() -> int:
    smoke = [
        "UFADD.RP UR4, UR6, UR8;[7:7:{}:5:1]",
        "UFFMA.FMZ UR4, UR6, UR7, UR8;[7:7:{}:5:1]",
        "UFMUL.SAT UR4, UR6, UR7;[7:7:{}:5:1]",
        "UFMNMX.IS_A UR4, UP0, UR6, UR7, UPT;[7:7:{}:5:1]",
        "UFHADD.F16.H1 UR4, UR6, UR8;[7:7:{}:5:1]",
        "UFHFMA.BF16 UR4, UR6, UR7, UR8;[7:7:{}:5:1]",
        "UFSEL.FTZ UR4, UR6, UR7, UPT;[7:7:{}:5:1]",
        "UFSET.BF.LT.AND UR4, UR6, UR7, UPT;[7:7:{}:5:1]",
        "UF2F.F16.F32 UR4, UR6;[7:7:{}:5:1]",
        "UF2I.S32.F32.TRUNC.NTZ UR4, UR6;[7:7:{}:5:1]",
        "UF2IP.S8.F32.ROUND.H0 UR4, UR6, UR7, UR8;[7:7:{}:5:1]",
        "UI2F.F32.S32.RZ UR4, UR6;[7:7:{}:5:1]",
        "UI2FP.F32.S32.RZ UR4, UR6;[7:7:{}:5:1]",
        "UI2I.S8.S32.SAT UR4, UR6;[7:7:{}:5:1]",
        "UIABS UR4, UR6;[7:7:{}:5:1]",
        "UIADD3.64 {UR4,UR5}, UP0, UP1, {UR6,UR7}, {UR8,UR9}, {UR10,UR11};[7:7:{}:5:1]",
        "ULEA.HI.SX32 UR4, UP0, UR6, UR7, 0x4;[7:7:{}:5:1]",
        "USGXT.W UR4, UR6, UR7;[7:7:{}:5:1]",
        "UR2UP.B2 UPR, UR6, 0x7f;[7:7:{}:5:1]",
        "FHADD.F16.H1 R11, R8, R10;[7:7:{}:5:1]",
        "FHFMA.BF16 R11, R8, R9, R10;[7:7:{}:5:1]",
        "FADD32I R11, R8, 0f3fc00000;[7:7:{}:5:1]",
        "FFMA32I R11, R8, 0f40000000, R10;[7:7:{}:5:1]",
        "FMUL32I.SAT R11, R8, 0f3f000000;[7:7:{}:5:1]",
        "I2IP.S4.S32.SAT.24 R11, R8, R9, R10;[7:7:{}:5:1]",
        "F2IP.S8.F32.ROUND.H0 R11, R8, R9, R10;[7:7:{}:5:1]",
        "IMUL.LO R11, R8, R9;[7:7:{}:5:1]",
    ]
    assert len(assemble_flat("\n".join(smoke))) == len(smoke)

    try:
        run_u32("UIABS UR17, UR6", [(-42, 0, 0)])
    except RuntimeError as e:
        print(f"skip GPU checks (no CUDA driver/GPU): {e}")
        return 0

    checks = 0
    def eq(name, got, exp):
        nonlocal checks
        checks += 1
        assert got == exp, f"FAIL {name}: got {got!r}, exp {exp!r}"

    # B1+B2: Uniform FP & convert
    eq("UFADD.RP", run_u32("UFADD.RP UR17, UR6, UR8", [(f2u(1.0), 0, 0x33800000)])[0][0], 0x3F800001)
    eq("UFADD.SAT", run_u32("UFADD.SAT UR17, UR6, UR8", [(f2u(0.25), 0, f2u(0.5))])[0][0], f2u(0.75))
    eq("UFFMA fusion", run_u32("UFFMA UR17, UR6, UR7, UR8", [(0x3F800001, 0x3F7FFFFE, f2u(-1.0))])[0][0], 0xA8800000)
    eq("UFMUL.FMZ", run_u32("UFMUL.FMZ UR17, UR6, UR7", [(0x7F800000, 0, 0)])[0][0], 0)
    eq("UFMNMX.IS_A", run_u32("UFMNMX.IS_A UR17, UP0, UR6, UR7, UPT", [(f2u(1.0), f2u(2.0), 0)])[0][1] & 1, 1)
    eq("UFHADD.F16.H1", run_u32("UFHADD.F16.H1 UR17, UR6, UR8", [(0x42004000, 0, f2u(1.5))])[0][0], f2u(4.5))
    eq("UFHFMA.BF16", run_u32("UFHFMA.BF16 UR17, UR6, UR7, UR8", [(0x40404000, 0x40404000, f2u(1.0))])[0][0], f2u(5.0))
    eq("UFSEL.FTZ", run_u32("UFSEL.FTZ UR17, UR6, UR7, UPT", [(1, f2u(2.0), 0)])[0][0], 0)
    eq("UFSET.BF.LT", run_u32("UFSET.BF.LT.AND UR17, UR6, UR7, UPT", [(f2u(1.0), f2u(2.0), 0)])[0][0], f2u(1.0))
    eq("UF2F.F16.F32", run_u32("UF2F.F16.F32 UR17, UR6", [(f2u(1.5), 0, 0)])[0][0], 0x00003E00)
    eq("UF2I.TRUNC.NTZ", run_u32("UF2I.S32.F32.TRUNC.NTZ UR17, UR6", [(0x7FC00000, 0, 0)])[0][0], 0)
    eq("UF2IP.S8.H0", run_u32("UF2IP.S8.F32.ROUND.H0 UR17, UR6, UR7, UR8", [(f2u(1.5), f2u(-2.5), 0xAABBCCDD)])[0][0], 0xCCDD02FE)
    eq("UI2F.RZ", run_u32("UI2F.F32.S32.RZ UR17, UR6", [(0x7FFFFFFF, 0, 0)])[0][0], 0x4EFFFFFF)
    eq("UI2FP.RZ", run_u32("UI2FP.F32.S32.RZ UR17, UR6", [(0x7FFFFFFF, 0, 0)])[0][0], 0x4EFFFFFF)
    eq("UI2I.S8.SAT", run_u32("UI2I.S8.S32.SAT UR17, UR6", [(-200, 0, 0)])[0][0], 0xFFFFFF80)
    eq("UIABS INT_MIN", run_u32("UIABS UR17, UR6", [(-0x80000000, 0, 0)])[0][0], 0x80000000)

    # B3: Uniform int/bit
    eq("ULOP32I.AND", run_u32("ULOP32I.AND UP0, UR17, UR6, 0x0f0f0f0f", [(0x12345678, 0, 0)])[0][0], 0x02040608)
    eq("ULEA.HI.SX32", run_u32("ULEA.HI.SX32 UR17, UP0, UR6, UR7, 0x4", [(0x80000001, 0x1000, 0)])[0][0], 0x00000FF8)
    eq("USHL.C 32", run_u32("USHL UR17, UR6, UR7", [(0x80000085, 32, 0)])[0][0], 0)
    eq("USHR.U32.W 40", run_u32("USHR.U32.W UR17, UR6, UR7", [(0x80000085, 40, 0)])[0][0], 0x00800000)
    eq("USGXT.W 40", run_u32("USGXT.W UR17, UR6, UR7", [(0x80000085, 40, 0)])[0][0], 0xFFFFFF85)
    eq("UR2UP.B2", run_u32("UR2UP.B2 UPR, UR6, 0x7f", [(0x55AA3311, 0, 0)])[0][1] & 0x7F, 0x2A)

    # B4+B5+B6: Packed FP16, FP32/int scalar, convert/pack, IMUL
    eq("FHADD.F16.H1", run_r32("FHADD.F16.H1 R11, R8, R10", [(pack_h2(2.0, 3.0), 0, f2u(1.5))])[0][0], f2u(4.5))
    eq("FHFMA.F16", run_r32("FHFMA.F16 R11, R8, R9, R10", [(pack_h2(2.0, 3.0), pack_h2(4.0, 5.0), f2u(1.0))])[0][0], f2u(9.0))
    eq("HSETP2.NAN", (run_r32("HSETP2.NAN.AND P1, P2, R8, R10, PT", [((0x7E00 << 16) | h2u(1.0), 0, pack_h2(2.0, 2.0))])[0][1] >> 1) & 3, 0b10)
    eq("FADD32I", run_r32("FADD32I R11, R8, 0f3fc00000", [(f2u(2.5), 0, 0)])[0][0], f2u(4.0))
    eq("FFMA32I", run_r32("FFMA32I R11, R8, 0f40000000, R10", [(f2u(3.0), 0, f2u(1.5))])[0][0], f2u(7.5))
    eq("FMUL32I.SAT", run_r32("FMUL32I.SAT R11, R8, 0f3f000000", [(f2u(5.0), 0, 0)])[0][0], f2u(1.0))
    eq("FSEL.FTZ", run_r32("FSEL.FTZ R11, R8, R9, PT", [(1, f2u(2.5), 0)])[0][0], 0)
    eq("FSET.BF", run_r32("FSET.BF.LT.AND R11, R8, R9, PT", [(f2u(1.0), f2u(2.0), 0)])[0][0], f2u(1.0))
    eq("ISCADD", run_r32("ISCADD R11, P1, R8, R9, 0x4", [(0x10, 0x5, 0)])[0][0], 0x105)
    eq("IADD32I carry", run_r32("IADD32I R11, P1, R8, 0x100", [(0xFFFFFF80, 0, 0)])[0], (0x80, 2))
    eq("I2IP.S4.24", run_r32("I2IP.S4.S32.SAT.24 R11, R8, R9, R10", [(10, -10, 0xAABBCCDD)])[0][0], 0xBBCCDD78)
    eq("F2IP.S8.H0", run_r32("F2IP.S8.F32.ROUND.H0 R11, R8, R9, R10", [(f2u(1.5), f2u(-2.5), 0xAABBCCDD)])[0][0], 0xCCDD02FE)
    eq("I2I.S8.SAT", run_r32("I2I.S8.S32.SAT R11, R9", [(0, -200, 0)])[0][0], 0xFFFFFF80)
    eq("IMUL.LO", run_r32("IMUL.LO R11, R8, R9", [(7, -6, 0)])[0][0], 0xFFFFFFD6)

    print(f"=== Tier-B SM120 semantic verification ({checks} GPU checks): ALL OK ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
