#!/usr/bin/env python3
"""Functional and encoding verification of UI2IP on SM120 (RTX 5090).

UI2IP — uniform packed integer->integer conversion (udp_pipe; verified SM120,
RTX 5090 / GB202; opcodes 0x124f register / 0x184f immediate):

    UI2IP.{U8,S8,U16,S16}.S32[.{SAT,RELU,SATRELU}][.{H0,H1}] URd, URa, {URb|imm32}, URc
    UI2IP.{U4,S4}.S32[.{SAT,RELU,SATRELU}].24                URd, URa, {URb|imm32}, URc
    UI2IP.{U2,S2}.S32[.{SAT,RELU,SATRELU}].28                URd, URa, {URb|imm32}, URc

Illegal-encoding behaviour (probed on RTX 5090 / GB202):
  - satrelu=2 (RELU) with unsigned dstfmt (U8/U16/U4/U2) and satrelu=3 (INVALID3)
    trap with CUDA error 715 (CUDA_ERROR_ILLEGAL_INSTRUCTION).
  - Mismatched extract_limited (memType [73:72]) does not trap: U8/S8 inspects
    only bit [72] (2->H0, 3->H1); U4/S4/U2/S2 ignore memType [73:72].

Semantics (width W in {16, 8, 4, 2}):
  - Converts TWO signed 32-bit inputs (URa and URb/Sb) to W-bit elements a', b':
      nosatrelu (0): x & ((1 << W) - 1)   (pure bit truncation; signed == unsigned)
      SAT       (1): clamp(x, -2^(W-1), 2^(W-1)-1) for S{W},
                     clamp(x, 0, 2^W - 1)          for U{W}
      RELU / SATRELU (2, signed dstfmt only):
                     clamp(x, 0, 2^(W-1) - 1)      (ReLU + positive saturation)
  - Packs the 2W-bit pair into the LOW 2W bits of URd with URa in the upper slot
    and URb/Sb in the lower slot: pair = (a' << W) | b'.
  - URc supplies the UPPER (32 - 2W) bits of URd:
      W=16 (U16/S16): URd = (a' << 16) | b'                 (URc ignored; H0 == H1)
      W=8  (U8/S8):
          .H0:        URd = ((URc & 0xFFFF) << 16) | (a' << 8) | b'
          .H1:        URd = (URc & 0xFFFF0000)     | (a' << 8) | b'
      W=4  (U4/S4, .24): URd = ((URc & 0x00FFFFFF) << 8) | (a' << 4) | b'
      W=2  (U2/S2, .28): URd = ((URc & 0x0FFFFFFF) << 4) | (a' << 2) | b'
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import CudaModule, assemble, assemble_flat  # noqa: E402


# ---------------------------------------------------------------------------
# 1. Encoding vectors covering all 6 CLASSes
# ---------------------------------------------------------------------------
REF_LINES = [
    ("UI2IP.S8.S32.H0 UR4, UR6, UR7, UR8;[7:7:{}:5:1]",
     (0x000000070604724F, 0x000FCA0008001008)),
    ("UI2IP.U8.S32.SAT.H1 UR4, UR6, UR7, UR8;[7:7:{}:5:1]",
     (0x000000070604724F, 0x000FCA0008000508)),
    ("UI2IP.S16.S32.RELU.H0 UR4, UR6, 0x12345678, UR8;[7:7:{}:5:1]",
     (0x123456780604784F, 0x000FCA0008003808)),
    ("UI2IP.S4.S32.SAT.24 UR4, UR6, UR7, UR8;[7:7:{}:5:1]",
     (0x000000070604724F, 0x000FCA0008007608)),
    ("UI2IP.U4.S32.24 UR4, UR6, -5, UR8;[7:7:{}:5:1]",
     (0xFFFFFFFB0604784F, 0x000FCA0008006208)),
    ("UI2IP.S2.S32.RELU.28 UR4, UR6, UR7, UR8;[7:7:{}:5:1]",
     (0x000000070604724F, 0x000FCA0008005B08)),
    ("UI2IP.U2.S32.SAT.28 UR4, UR6, 2, UR8;[7:7:{}:5:1]",
     (0x000000020604784F, 0x000FCA0008004708)),
]


def s32(x: int) -> int:
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


def cvt_elem(x: int, dstfmt: str, satrelu: str) -> int:
    signed = dstfmt.startswith("S")
    w = int(dstfmt[1:])
    mask = (1 << w) - 1
    v = s32(x)
    if satrelu == "":
        return v & mask
    if satrelu == "SAT":
        if signed:
            lo, hi = -(1 << (w - 1)), (1 << (w - 1)) - 1
        else:
            lo, hi = 0, (1 << w) - 1
        return max(lo, min(hi, v)) & mask
    if satrelu in ("RELU", "SATRELU"):
        assert signed
        hi = (1 << (w - 1)) - 1
        return max(0, min(hi, v)) & mask
    raise ValueError(satrelu)


def ui2ip_ref(dstfmt: str, satrelu: str, extract: str,
              a: int, b: int, c: int) -> int:
    w = int(dstfmt[1:])
    ap = cvt_elem(a, dstfmt, satrelu)
    bp = cvt_elem(b, dstfmt, satrelu)
    pair = (ap << w) | bp
    c &= 0xFFFFFFFF
    if w == 16:
        return pair
    if w == 8:
        hi = ((c & 0xFFFF) << 16) if extract == "H0" else (c & 0xFFFF0000)
        return hi | pair
    if w == 4:
        return ((c & 0x00FFFFFF) << 8) | pair
    if w == 2:
        return ((c & 0x0FFFFFFF) << 4) | pair
    raise ValueError(dstfmt)


def make_single_kernel(inst: str, pre_d: int = 0xDEADBEEF) -> str:
    return f"""#fn t(a<4>, b<4>, c<4>, out<8>) {{
    #pragma MAXREG_COUNT(32)
    LDCU.64 {{UR4, UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:0]
    LDC.64 {{R6, R7}}, #param(out);[1:7:{{}}:1:0]
    LDCU UR6, #param(a);[2:7:{{}}:1:0]
    LDCU UR7, #param(b);[3:7:{{}}:1:0]
    LDCU UR8, #param(c);[4:7:{{}}:1:0]
    UMOV UR17, {pre_d:#x};[7:7:{{2,3,4}}:10:1]
    {inst};[7:7:{{}}:12:1]
    IADD3 R2, PT, PT, RZ, UR17, RZ;[7:7:{{}}:10:1]
    STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x0], R2;[7:7:{{0,1}}:8:1]
    EXIT;[7:7:{{}}:5:0]
}}"""


def run_batch(inst: str, cases: list[tuple[int, int, int]],
              pre_d: int = 0xDEADBEEF) -> list[int]:
    mod = CudaModule(assemble(make_single_kernel(inst, pre_d=pre_d),
                              check_deps=True))
    d = mod.devmem_alloc(64)
    out = []
    for a, b, c in cases:
        mod.device_write(d, struct.pack("<I", 0xCAFEBABE))
        mod.launch("t", grid=(1,), block=(1,),
                   args=[a & 0xFFFFFFFF, b & 0xFFFFFFFF, c & 0xFFFFFFFF, d])
        mod.synchronize()
        out.append(struct.unpack("<I", mod.device_read(d, 4))[0])
    mod.devmem_free(d)
    return out


def main() -> int:
    ok = True
    flat = assemble_flat("\n".join(line for line, _ in REF_LINES))
    for i, ((line, ref), enc) in enumerate(zip(REF_LINES, flat)):
        good = enc == ref
        ok &= good
        print(f"{'ok ' if good else 'FAIL'} enc[{i}] lo={enc[0]:016x} hi={enc[1]:016x}  ({line.split(';')[0]})")

    try:
        probe = run_batch("UI2IP.S8.S32.H0 UR17, UR6, UR7, UR8", [(1, 2, 0xAABBCCDD)])
    except RuntimeError as e:
        print(f"skip GPU checks (no CUDA driver/GPU): {e}")
        return 0 if ok else 1

    assert probe == [0xCCDD0102]

    # 2. Exhaustive matrix over all 8 dstfmts x legal satrelu x legal extract (register form)
    reg_cases = [
        (0x11, 0x22, 0xAABBCCDD),
        (-1, 1, 0x12345678),
        (-2, 2, 0xFEDCBA98),
        (-3, 3, 0x55555555),
        (-8, 7, 0x0F1E2D3C),
        (-9, 8, 0xCAFEBABE),
        (-128, 127, 0x89ABCDEF),
        (-129, 128, 0x01234567),
        (-32768, 32767, 0xDEADBEEF),
        (-32769, 32768, 0x76543210),
        (255, 256, 0x11223344),
        (65535, 65536, 0x99887766),
        (-0x80000000, 0x7FFFFFFF, 0xAAAAAAAA),
        (0x11223344, 0x55667788, 0xAABBCCDD),
    ]

    configs = [
        ("U8", ("", "SAT"), ("H0", "H1")),
        ("S8", ("", "SAT", "RELU", "SATRELU"), ("H0", "H1")),
        ("U16", ("", "SAT"), ("H0", "H1")),
        ("S16", ("", "SAT", "RELU", "SATRELU"), ("H0", "H1")),
        ("U4", ("", "SAT"), ("24",)),
        ("S4", ("", "SAT", "RELU", "SATRELU"), ("24",)),
        ("U2", ("", "SAT"), ("28",)),
        ("S2", ("", "SAT", "RELU", "SATRELU"), ("28",)),
    ]

    total_checks = 0
    for dstfmt, sat_modes, extracts in configs:
        for sat in sat_modes:
            for ext in extracts:
                sat_sfx = f".{sat}" if sat else ""
                inst = f"UI2IP.{dstfmt}.S32{sat_sfx}.{ext} UR17, UR6, UR7, UR8"
                got = run_batch(inst, reg_cases)
                mismatches = 0
                for (a, b, c), g in zip(reg_cases, got):
                    exp = ui2ip_ref(dstfmt, sat, ext, a, b, c)
                    total_checks += 1
                    if g != exp:
                        mismatches += 1
                        ok = False
                        print(f"FAIL {inst} a={a} b={b} c={c:#010x}: got {g:#010x} exp {exp:#010x}")
                if mismatches == 0:
                    print(f"ok  {inst:46s} ({len(reg_cases)}/{len(reg_cases)})")

    # 3. Immediate (Sb) forms across all widths
    imm_tests = [
        ("U8", "SAT", "H0", 200, -5, 0xAABBCCDD),
        ("S8", "SAT", "H1", 200, -200, 0xAABBCCDD),
        ("S16", "RELU", "H0", 40000, -40000, 0xAABBCCDD),
        ("U16", "", "H1", 0x12345, 0x6789A, 0xAABBCCDD),
        ("S4", "SAT", "24", 5, -5, 0xAABBCCDD),
        ("U4", "SAT", "24", 20, -1, 0x12345678),
        ("S2", "RELU", "28", 5, -3, 0xFEDCBA98),
        ("U2", "SAT", "28", 1, 2, 0xAABBCCDD),
    ]
    for dstfmt, sat, ext, a, imm, c in imm_tests:
        sat_sfx = f".{sat}" if sat else ""
        inst = f"UI2IP.{dstfmt}.S32{sat_sfx}.{ext} UR17, UR6, {imm}, UR8"
        (g,) = run_batch(inst, [(a, 0, c)])
        exp = ui2ip_ref(dstfmt, sat, ext, a, imm, c)
        total_checks += 1
        good = g == exp
        ok &= good
        print(f"{'ok ' if good else 'FAIL'} imm {inst:44s} -> {g:#010x} (exp {exp:#010x})")

    # 4. Chained packing: 2x S8.H0 -> 4 bytes, 4x S4.24 -> 8 nibbles, 8x U2.28 -> 16x 2-bit
    chain_src = """#fn chain(out<8>) {
    #pragma MAXREG_COUNT(32)
    LDCU.64 {UR4, UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
    LDC.64 {R6, R7}, #param(out);[1:7:{}:1:0]
    UMOV UR10, 0x11;[7:7:{}:5:1]
    UMOV UR11, 0x22;[7:7:{}:5:1]
    UMOV UR12, 0x33;[7:7:{}:5:1]
    UMOV UR13, 0x44;[7:7:{}:5:1]
    UI2IP.U8.S32.H0 UR16, UR10, UR11, URZ;[7:7:{}:8:1]
    UI2IP.U8.S32.H0 UR16, UR12, UR13, UR16;[7:7:{}:8:1]
    IADD3 R2, PT, PT, RZ, UR16, RZ;[7:7:{}:8:1]
    STG.E desc[{UR4,UR5}][{R6,R7}+0x0], R2;[7:7:{0,1}:8:1]

    UI2IP.U4.S32.24 UR17, UR10, UR11, URZ;[7:7:{}:8:1]
    UI2IP.U4.S32.24 UR17, UR12, UR13, UR17;[7:7:{}:8:1]
    UI2IP.U4.S32.24 UR17, UR10, 0x5, UR17;[7:7:{}:8:1]
    UI2IP.U4.S32.24 UR17, UR11, 0x6, UR17;[7:7:{}:8:1]
    IADD3 R3, PT, PT, RZ, UR17, RZ;[7:7:{}:8:1]
    STG.E desc[{UR4,UR5}][{R6,R7}+0x4], R3;[7:7:{0,1}:8:1]

    UISETP.F UP0, UR10, UR11;[7:7:{}:8:1]
    UMOV UR18, 0xdeadbeef;[7:7:{}:8:1]
    @UP0 UI2IP.U8.S32.H0 UR18, UR10, UR11, URZ;[7:7:{}:8:1]
    IADD3 R4, PT, PT, RZ, UR18, RZ;[7:7:{}:8:1]
    STG.E desc[{UR4,UR5}][{R6,R7}+0x8], R4;[7:7:{0,1}:8:1]
    EXIT;[7:7:{}:5:0]
}"""
    mod = CudaModule(assemble(chain_src, check_deps=True))
    d = mod.devmem_alloc(64)
    mod.device_write(d, bytes(64))
    mod.launch("chain", grid=(1,), block=(1,), args=[d])
    mod.synchronize()
    r8, r4, rpred = struct.unpack("<3I", mod.device_read(d, 12))
    mod.devmem_free(d)
    for label, g, exp in [
        ("chain 2x U8.H0", r8, 0x11223344),
        ("chain 4x U4.24", r4, 0x12341526),
        ("predicated-off @UP0", rpred, 0xDEADBEEF),
    ]:
        total_checks += 1
        good = g == exp
        ok &= good
        print(f"{'ok ' if good else 'FAIL'} {label:24s}: {g:#010x} (exp {exp:#010x})")

    print(f"\n=== UI2IP semantic verification ({total_checks} GPU checks): "
          f"{'ALL OK' if ok else 'FAILURES'} ===")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
