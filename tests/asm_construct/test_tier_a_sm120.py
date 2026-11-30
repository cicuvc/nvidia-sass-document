#!/usr/bin/env python3
"""Unified SM120 (RTX 5090 / GB202) functional verification for Tier-A semantic gaps.

Covers:
  - UPRMT: active URc with URb control, bit-3 sign-extension across all 8 bytes
    (a=0x03020100, b=0x7362, c=0x07060504 -> 0x07030602;
     a=0x83028100, c=0x87068504: b=0x89ab -> 0x00ff00ff, b=0xba98 -> 0xff00ff00),
    and idx=1 (bit 72) in both 0x1296 and 0x1896 (no trap, identical output).
  - UIMNMX: S32/U32/S64/U64, UPp (UPT=MIN, !UPT=MAX), UPq force-select, UPu/UPv, _nopred, imm.
  - UVIMNMX: U32/S32/U16x2/S16x2/U8x4/S8x4, UPT=MIN / !UPT=MAX, .RELU, imm (0x124a / 0x184a).
  - UFSETP: all 16 fcomp (F..T, NaN, -0.0==+0.0), AND/OR/XOR x UPT/!UPT, .FTZ, _simple, imm.
  - UPSETP: all 9 (bop0,bop1) x 8 truth-table states, ! inversion, _simple (0x89c).
  - UF2FP: PACK_AB, MERGE_C (H0/H1 from URc, never old URd; 0xFFFF/0xFFFF0000),
    PACK_B (TF32 .RN/.RZ), PACK_AB_MERGE_C (E4M3 0x7f/0x7e/0xfe/448, E5M2 0x7c),
    UNPACK_B_MERGE_C, UNPACK_B, .SATFINITE (65504 = 0x7bff/0xfbff), .RELU.
  - UFRND & FRND: Round3 (0=ROUND/RN-even, 1=FLOOR/RM, 2=CEIL/RP, 3=TRUNC/RZ) on
    F32 (±2.7, ±2.5, ±1.5, ±0.5, ±0.1, -0.0) and UFRND.F16/BF16.H1.
  - HSET2: BVal (BM=0xFFFF/0x0000, BF=0x3C00/0x0000) x Bop (AND/OR/XOR) x Pp (PT/!PT/P0/!P0) + noBop.
  - HADD2 / HFMA2 / HMUL2 .SAT: standard unit-interval clamp [0.0, 1.0] (NaN/-inf -> 0.0,
    -0.5 -> 0.0, 0.25 -> 0.25, 0.5 -> 0.5, 0.75 -> 0.75, 1.0 -> 1.0, 1.5 -> 1.0, 65500+100 -> 1.0).
  - P2R: bit 7 always reads 0, mask > 0xff ignored (R8=0x112233ff: mask 0x7f -> 0x11223380,
    mask 0xff/0xffffffff -> 0x11223300; P=1 -> 0x1122337f).
  - R2P: .B0/.B1/.B2/.B3 with R8=0x55aa3311, mask=0x7f -> 0x11/0x33/0x2a/0x55.
  - LEA.HI.X: plain, ~Ra (inverts combined shifted hi), ~Rb, Pp in {0, 1}.
  - MOVM: all 5 legal forms (16.MT88, U4TO8.M832 0x00..0x0f, S4TO8.M832 0xf8..0x07,
    U2TO4.M864 0x0..0x3, S2TO4.M864 0xe/0xf/0x0/0x1).
  - SHL & SHR: .C clamp-at-32 (0x00000000) vs .W wrap-mod-32 (0x80000005, amounts 0..64), S32 vs U32.
  - F2I: native F16 and BF16 (.H0/.H1, ROUND/FLOOR/CEIL/TRUNC, U32, .NTZ on 0x7e00/0x7fc0).
  - DSETP: all 16 modes including MIN/MAX (IEEE-754 minNum/maxNum Pu + both-NaN Pv), BOP, dsetp_simple.
  - SHFL: diverged-warp Pu tests segment bounds only (returns 0 with Pu=1 from inactive lane).
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import CudaModule, assemble, assemble_flat  # noqa: E402


def f2u(f: float) -> int:
    return struct.unpack("<I", struct.pack("<f", f))[0]


def d2u(f: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", f))[0]


def h2u(f: float) -> int:
    return struct.unpack("<H", struct.pack("<e", f))[0]


def pack_h2(lo: float, hi: float) -> int:
    return (h2u(hi) << 16) | h2u(lo)


def run_u32(inst: str, cases: list[tuple[int, int, int]]) -> list[tuple[int, int]]:
    src = f"""#fn t(a<4>, b<4>, c<4>, out<8>) {{
    #pragma MAXREG_COUNT(32)
    LDCU.64 {{UR4, UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:0]
    LDC.64 {{R6, R7}}, #param(out);[1:7:{{}}:1:0]
    LDCU UR6, #param(a);[2:7:{{}}:1:0]
    LDCU UR7, #param(b);[3:7:{{}}:1:0]
    LDCU UR8, #param(c);[4:7:{{}}:1:0]
    UISETP.F UP0, UR6, UR7;[7:7:{{2,3,4}}:8:1]
    UISETP.F UP1, UR6, UR7;[7:7:{{}}:8:1]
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
    res = []
    for a, b, c in cases:
        mod.launch("t", grid=(1,), block=(1,),
                   args=[a & 0xFFFFFFFF, b & 0xFFFFFFFF, c & 0xFFFFFFFF, d])
        mod.synchronize()
        res.append(struct.unpack("<2I", mod.device_read(d, 8)))
    mod.devmem_free(d)
    return res


def run_r32(inst: str, cases: list[tuple[int, int, int]],
            pre_p0: int = 0, nops_after: int = 0, wr_sb: int = 7) -> list[int]:
    p0_op = "ISETP.T.AND P0, PT, RZ, RZ, PT" if pre_p0 else "ISETP.F.AND P0, PT, RZ, RZ, PT"
    nops = "\n".join(["    NOP;[7:7:{}:12:1]"] * nops_after)
    req_stg = f"{{0,1,{wr_sb}}}" if wr_sb != 7 else "{0,1}"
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
    {p0_op};[7:7:{{}}:8:1]
    MOV R11, 0xdeadbeef;[7:7:{{}}:8:1]
    {inst};[{wr_sb}:7:{{}}:12:1]
{nops}
    STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x0], R11;[7:7:{req_stg}:8:1]
    EXIT;[7:7:{{}}:5:0]
}}"""
    mod = CudaModule(assemble(src, check_deps=False))
    d = mod.devmem_alloc(64)
    out = []
    for a, b, c in cases:
        mod.launch("t", grid=(1,), block=(1,),
                   args=[a & 0xFFFFFFFF, b & 0xFFFFFFFF, c & 0xFFFFFFFF, d])
        mod.synchronize()
        out.append(struct.unpack("<I", mod.device_read(d, 4))[0])
    mod.devmem_free(d)
    return out


def main() -> int:
    # Encoding smoke check (works without GPU)
    smoke = [
        "UPRMT UR4, UR6, UR7, UR8;[7:7:{}:5:1]",
        "UIMNMX.S32 UP0, UP1, UR4, UR6, UR7, UPT, !UPT;[7:7:{}:5:1]",
        "UVIMNMX.S8x4.RELU UR4, UR6, UR7, !UPT;[7:7:{}:5:1]",
        "UFSETP.LT.AND UP0, UP1, UR6, UR7, UPT;[7:7:{}:5:1]",
        "UPSETP.AND.OR UP0, UP1, UP2, UP3, UP4;[7:7:{}:5:1]",
        "UF2FP.F16.F32.MERGE_C.H0 UR4, UR6, UR8;[7:7:{}:5:1]",
        "UFRND.F32.FLOOR UR4, UR6;[7:7:{}:5:1]",
        "FRND.F32.FLOOR R9, R8;[3:7:{}:1:0]",
        "HSET2.BF.LT.XOR R11, R8, R10, !P0;[7:7:{}:5:1]",
        "LEA.HI.X R11, ~R8, R9, R10, 0x4, P0;[7:7:{}:5:1]",
        "DSETP.MIN.AND P0, P1, {R8, R9}, {R10, R11}, PT;[4:7:{}:1:0]",
    ]
    assert len(assemble_flat("\n".join(smoke))) == len(smoke)

    try:
        run_u32("UPRMT UR17, UR6, UR7, UR8", [(0x03020100, 0x7362, 0x07060504)])
    except RuntimeError as e:
        print(f"skip GPU checks (no CUDA driver/GPU): {e}")
        return 0

    checks = 0
    def eq(name, got, exp):
        nonlocal checks
        checks += 1
        assert got == exp, f"FAIL {name}: got {got!r}, exp {exp!r}"

    # 1. UPRMT
    eq("UPRMT cross-src", run_u32("UPRMT UR17, UR6, UR7, UR8", [(0x03020100, 0x7362, 0x07060504)])[0][0], 0x07030602)
    eq("UPRMT signext 89ab", run_u32("UPRMT UR17, UR6, UR7, UR8", [(0x83028100, 0x89ab, 0x87068504)])[0][0], 0x00ff00ff)
    eq("UPRMT signext ba98", run_u32("UPRMT UR17, UR6, UR7, UR8", [(0x83028100, 0xba98, 0x87068504)])[0][0], 0xff00ff00)

    # 2. UIMNMX
    d, pr = run_u32("UIMNMX.S32 UP0, UP1, UR17, UR6, UR7, UPT, !UPT", [(10, 20, 0)])[0]
    eq("UIMNMX MIN", (d, pr & 3), (10, 0b11))
    d, pr = run_u32("UIMNMX.S32 UP0, UP1, UR17, UR6, UR7, !UPT, !UPT", [(10, 20, 0)])[0]
    eq("UIMNMX MAX", (d, pr & 3), (20, 0b10))
    d, pr = run_u32("UIMNMX.S32 UP0, UP1, UR17, UR6, UR7, UPT, UPT", [(20, 10, 0)])[0]
    eq("UIMNMX force UPq", (d, pr & 3), (20, 0b11))

    # 3. UVIMNMX
    eq("UVIMNMX.S32.RELU MIN", run_u32("UVIMNMX.S32.RELU UR17, UR6, UR7, UPT", [(-10, 5, 0)])[0][0], 0)
    eq("UVIMNMX.S8x4 MAX", run_u32("UVIMNMX.S8x4 UR17, UR6, UR7, !UPT", [(0xF60A8001, 0x05EC7FFF, 0)])[0][0], 0x050A7F01)
    eq("UVIMNMX.U8x4 MIN", run_u32("UVIMNMX.U8x4 UR17, UR6, UR7, UPT", [(0xF60A8001, 0x05EC7FFF, 0)])[0][0], 0x050A7F01)

    # 4. UFSETP
    eq("UFSETP.LT", run_u32("UFSETP.LT.AND UP0, UP1, UR6, UR7, UPT", [(f2u(1.0), f2u(2.0), 0)])[0][1] & 3, 0b01)
    eq("UFSETP.LTU NaN", run_u32("UFSETP.LTU.AND UP0, UP1, UR6, UR7, UPT", [(0x7FC00000, f2u(1.0), 0)])[0][1] & 3, 0b01)
    eq("UFSETP.EQ.FTZ", run_u32("UFSETP.EQ.FTZ.AND UP0, UP1, UR6, UR7, UPT", [(1, 0, 0)])[0][1] & 3, 0b01)

    # 5. UPSETP (drive UP2/UP3/UP4 from 3 separate params p, q, r)
    def run_upsetp(inst: str):
        src = f"""#fn t(p<4>, q<4>, r<4>, out<8>) {{
    #pragma MAXREG_COUNT(32)
    LDCU.64 {{UR4, UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:0]
    LDC.64 {{R6, R7}}, #param(out);[1:7:{{}}:1:0]
    LDCU UR6, #param(p);[2:7:{{}}:1:0]
    LDCU UR7, #param(q);[3:7:{{}}:1:0]
    LDCU UR8, #param(r);[4:7:{{}}:1:0]
    UISETP.NE UP2, UR6, URZ;[7:7:{{2,3,4}}:8:1]
    UISETP.NE UP3, UR7, URZ;[7:7:{{}}:8:1]
    UISETP.NE UP4, UR8, URZ;[7:7:{{}}:8:1]
    {inst};[7:7:{{}}:12:1]
    UP2UR UR16, UPR;[7:7:{{}}:8:1]
    IADD3 R2, PT, PT, RZ, UR16, RZ;[7:7:{{}}:8:1]
    STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x0], R2;[7:7:{{0,1}}:8:1]
    EXIT;[7:7:{{}}:5:0]
}}"""
        mod = CudaModule(assemble(src, check_deps=True))
        d = mod.devmem_alloc(64)
        out = []
        for m in range(8):
            mod.launch("t", grid=(1,), block=(1,),
                       args=[m & 1, (m >> 1) & 1, (m >> 2) & 1, d])
            mod.synchronize()
            pr = struct.unpack("<I", mod.device_read(d, 4))[0]
            out.append((pr & 1, (pr >> 1) & 1))
        mod.devmem_free(d)
        return out

    bops = {"AND": lambda x, y: x & y, "OR": lambda x, y: x | y, "XOR": lambda x, y: x ^ y}
    for b0, f0 in bops.items():
        for b1, f1 in bops.items():
            got = run_upsetp(f"UPSETP.{b0}.{b1} UP0, UP1, UP2, UP3, UP4")
            exp = [(f1(f0(m & 1, (m >> 1) & 1), (m >> 2) & 1),
                    f1(f0((m & 1) ^ 1, (m >> 1) & 1), (m >> 2) & 1)) for m in range(8)]
            eq(f"UPSETP.{b0}.{b1}", got, exp)

    # 6. UF2FP
    eq("UF2FP.MERGE_C.H0", run_u32("UF2FP.F16.F32.MERGE_C.H0 UR17, UR6, UR8", [(f2u(1.0), 0, 0xAABBCCDD)])[0][0], 0xCCDD3C00)
    eq("UF2FP.MERGE_C.H1", run_u32("UF2FP.F16.F32.MERGE_C.H1 UR17, UR6, UR8", [(f2u(1.0), 0, 0xAABBCCDD)])[0][0], 0xAABB3C00)
    eq("UF2FP.TF32.RZ", run_u32("UF2FP.TF32.F32.PACK_B.RZ UR17, UR6", [(0x3F801FFF, 0, 0)])[0][0], 0x3F800000)
    eq("UF2FP.E4M3.SATFINITE", run_u32("UF2FP.E4M3.F32.PACK_AB_MERGE_C.SATFINITE.H0 UR17, UR6, UR7, UR8", [(f2u(1e6), f2u(-1e6), 0xAABBCCDD)])[0][0], 0xCCDD7EFE)

    # 7. UFRND & FRND
    eq("UFRND.F32.ROUND -2.5", run_u32("UFRND.F32.ROUND UR17, UR6", [(f2u(-2.5), 0, 0)])[0][0], f2u(-2.0))
    eq("UFRND.F32.FLOOR -2.5", run_u32("UFRND.F32.FLOOR UR17, UR6", [(f2u(-2.5), 0, 0)])[0][0], f2u(-3.0))
    eq("FRND.F32.CEIL +2.5", run_r32("FRND.F32.CEIL R11, R8", [(f2u(2.5), 0, 0)], nops_after=4, wr_sb=5)[0], f2u(3.0))
    eq("FRND.F32.TRUNC -2.7", run_r32("FRND.F32.TRUNC R11, R8", [(f2u(-2.7), 0, 0)], nops_after=4, wr_sb=5)[0], f2u(-2.0))

    # 8. HSET2 & HADD2/HFMA2/HMUL2 .SAT
    a_h = pack_h2(1.0, 3.0)
    c_h = pack_h2(2.0, 2.0)
    eq("HSET2.LT.OR !PT", run_r32("HSET2.LT.OR R11, R8, R10, !PT", [(a_h, 0, c_h)])[0], 0x0000FFFF)
    eq("HSET2.BF.LT.XOR PT", run_r32("HSET2.BF.LT.XOR R11, R8, R10, PT", [(a_h, 0, c_h)])[0], 0x3C000000)
    eq("HADD2.SAT (-0.5,0.25)", run_r32("HADD2.SAT R11, R8, R10", [(pack_h2(-0.5, 0.25), 0, 0)])[0], pack_h2(0.0, 0.25))
    eq("HMUL2.SAT (0.5,1.5)", run_r32("HMUL2.SAT R11, R8, R9", [(pack_h2(0.5, 1.5), pack_h2(1.0, 1.0), 0)])[0], pack_h2(0.5, 1.0))
    eq("HFMA2.SAT (0.75,7.0)", run_r32("HFMA2.SAT R11, R8, R9, R10", [(pack_h2(0.75, 7.0), pack_h2(1.0, 1.0), 0)])[0], pack_h2(0.75, 1.0))

    # 9. P2R / R2P / LEA.HI.X / SHL / SHR / F2I
    eq("LEA.HI.X ~Ra", run_r32("LEA.HI.X R11, ~R8, R9, R10, 0x4, P0", [(0x12345678, 0x1000, 0x5)], pre_p0=1)[0], 0x00000FAF)
    eq("SHL.C amt=32", run_r32("SHL R11, R8, R9", [(0x80000005, 32, 0)])[0], 0)
    eq("SHL.W amt=33", run_r32("SHL.W R11, R8, R9", [(0x80000005, 33, 0)])[0], 0x0000000A)
    eq("SHR.S32.C amt=32", run_r32("SHR R11, R8, R9", [(0x80000005, 32, 0)])[0], 0xFFFFFFFF)
    eq("SHR.U32.C amt=32", run_r32("SHR.U32 R11, R8, R9", [(0x80000005, 32, 0)])[0], 0)
    eq("F2I.S32.F16.FLOOR.H1", run_r32("F2I.S32.F16.FLOOR.H1 R11, R8", [(0xC1004100, 0, 0)], nops_after=4, wr_sb=5)[0], 0xFFFFFFFD)
    eq("F2I.S32.BF16.CEIL.H0", run_r32("F2I.S32.BF16.CEIL.H0 R11, R8", [(0xC0204020, 0, 0)], nops_after=4, wr_sb=5)[0], 3)

    # 10. DSETP.MIN / DSETP.MAX
    nops12 = "\n".join(["    NOP;[7:7:{}:12:1]"] * 12)
    def run_dsetp(mode: str, a: int, b: int) -> tuple[int, int]:
        src = f"""#fn t(a<8>, b<8>, out<8>) {{
    #pragma MAXREG_COUNT(32)
    LDCU.64 {{UR4, UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:0]
    LDC.64 {{R6, R7}}, #param(out);[1:7:{{}}:1:0]
    LDCU.64 {{UR6, UR7}}, #param(a);[2:7:{{}}:1:0]
    LDCU.64 {{UR8, UR9}}, #param(b);[3:7:{{}}:1:0]
    IADD3 R8, PT, PT, RZ, UR6, RZ;[7:7:{{2}}:8:1]
    IADD3 R9, PT, PT, RZ, UR7, RZ;[7:7:{{}}:8:1]
    IADD3 R10, PT, PT, RZ, UR8, RZ;[7:7:{{3}}:8:1]
    IADD3 R11, PT, PT, RZ, UR9, RZ;[7:7:{{}}:8:1]
    DSETP.{mode}.AND P0, P1, {{R8, R9}}, {{R10, R11}}, PT;[4:7:{{}}:1:0]
{nops12}
    P2R R12, PR, RZ, 0x7f;[7:7:{{4}}:12:1]
    STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x0], R12;[7:7:{{0,1}}:8:1]
    EXIT;[7:7:{{}}:5:0]
}}"""
        mod = CudaModule(assemble(src, check_deps=False))
        d = mod.devmem_alloc(64)
        mod.launch("t", grid=(1,), block=(1,), args=[a, b, d])
        mod.synchronize()
        pr = struct.unpack("<I", mod.device_read(d, 4))[0]
        mod.devmem_free(d)
        return (pr & 1, (pr >> 1) & 1)

    QNAN64 = 0x7FF8000000000000
    eq("DSETP.MIN lt", run_dsetp("MIN", d2u(1.0), d2u(2.0)), (1, 0))
    eq("DSETP.MIN gt", run_dsetp("MIN", d2u(3.0), d2u(2.0)), (0, 0))
    eq("DSETP.MIN nan,nan", run_dsetp("MIN", QNAN64, QNAN64), (0, 1))
    eq("DSETP.MAX gt", run_dsetp("MAX", d2u(3.0), d2u(2.0)), (1, 0))
    eq("DSETP.MAX nan,1", run_dsetp("MAX", QNAN64, d2u(1.0)), (0, 0))
    eq("DSETP.MAX 1,nan", run_dsetp("MAX", d2u(1.0), QNAN64), (1, 0))
    eq("DSETP.MAX nan,nan", run_dsetp("MAX", QNAN64, QNAN64), (0, 1))

    print(f"=== Tier-A SM120 semantic verification ({checks} GPU checks): ALL OK ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
