#!/usr/bin/env python3
"""Silicon probe for REDG (global atomic reduction) and REDS (shared atomic
reduction) semantics, types, and modifiers on RTX 5090 (GB202, sm_120).

Verified on RTX 5090 (GB202, sm_120): 54/54 checks PASS (23 REDG int + 16 REDG FP + 15 REDS):
- PTX red.global.* lowers to REDG.E.* (0x198e int, 0x19a6 FP) with .STRONG.{SM,GPU,SYS};
  PTX red.shared.{add,min,max,inc,dec,and,or,xor}.u32/s32 lowers to ATOMS.* RZ (0x198c,
  identical encoding to REDS), while red.shared.max.u64 and red.shared.add.f32 lower to
  ATOMS.CAST.SPIN.64 / ATOMS.CAST.SPIN loops.
- REDG int (0x98e/0x198e): ADD/MIN/MAX/INC/DEC/AND/OR/XOR on 32 lanes (ADD.U32=528,
  MIN.S32=-16, MIN.U32=0, MAX.S32=15, MAX.U32=0xFFFFFFFF, INC mod 10=2, DEC mod 10=3,
  AND=0, OR=0xFFFFFFFF, XOR=0x12345658); U64/S64 (ADD.U64=0x100000210, MIN.S64=-16,
  MAX.S64=15); all COP={EF,EL,LU,EU,NA}, SEM/SCO={WEAK,STRONG.CTA,STRONG.GPU,STRONG.SYS,
  STRONG.GPU.PRIVATE}, and uniform memdesc (0x198e) verified.
- REDG FP (0x9a6/0x19a6): ADD.F32.RN=48.0, ADD.F32.RN preserves denormal 0x00000001 (=1)
  while ADD.F32.FTZ.RN flushes to 0; ADD.F64.RN=40.0; ADD.F32x2.RN=(32.0, 64.0),
  ADD.F32x4.RN=(32.0, 64.0, 96.0, 128.0); F16x2/4/8.RN=0x5000 (32.0), BF16x2/4/8.RN=0x4200
  (32.0); MIN/MAX only legal on 16-bit types (F16x*/BF16x*), and MIN.F16x2.RN skips qNaN
  0x7e00 (retaining +10.0=0x4900 while reducing the other half to 2.0=0x4000).
- REDS (0x38c/0x198c, ALT of ATOMS with Rd=RZ): all 8 ops (ADD/MIN/MAX/INC/DEC/AND/OR/XOR)
  on 32b + ADD.U64; STRIDE X4 (0x10c), X8 (0x218), X16 (0x430) and uniform+X4 (0x80c)
  verified (=4).
"""

from __future__ import annotations

import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble  # noqa: E402


def run_ptxas_check() -> None:
    ptx = """\
.version 8.7
.target sm_120
.address_size 64
.visible .entry test_red(
    .param .u64 p_gu, .param .u64 p_gf, .param .u64 p_gd, .param .u64 p_out
) {
    .shared .align 16 .b8 smem[256];
    .reg .u64 %rd<10>; .reg .u32 %r<10>; .reg .b32 %rb<4>; .reg .f32 %f<6>; .reg .f64 %fd<4>;
    ld.param.u64 %rd1, [p_gu]; ld.param.u64 %rd2, [p_gf];
    ld.param.u64 %rd3, [p_gd]; ld.param.u64 %rd4, [p_out];
    mov.u32 %r1, %tid.x; mov.b32 %rb1, %r1; cvt.u64.u32 %rd5, %r1;
    mov.f32 %f1, 0f3f800000; mov.f32 %f2, 0f40000000;
    mov.f32 %f3, 0f40400000; mov.f32 %f4, 0f40800000;
    mov.f64 %fd1, 0d3ff0000000000000;
    red.relaxed.gpu.global.add.u32 [%rd1], %r1;
    red.relaxed.cta.global.min.s32 [%rd1+4], %r1;
    red.relaxed.sys.global.max.u64 [%rd1+8], %rd5;
    red.global.inc.u32 [%rd1+16], %r1;
    red.global.dec.u32 [%rd1+20], %r1;
    red.global.and.b32 [%rd1+24], %rb1;
    red.global.or.b32  [%rd1+28], %rb1;
    red.global.xor.b32 [%rd1+32], %rb1;
    red.relaxed.gpu.global.add.noftz.f16x2 [%rd2], %rb1;
    red.relaxed.gpu.global.add.noftz.bf16x2 [%rd2+4], %rb1;
    red.relaxed.gpu.global.add.f32 [%rd2+8], %f1;
    red.relaxed.gpu.global.add.v2.f32 [%rd2+16], {%f1, %f2};
    red.relaxed.gpu.global.add.v4.f32 [%rd2+32], {%f1, %f2, %f3, %f4};
    red.relaxed.gpu.global.add.f64 [%rd3], %fd1;
    mov.u32 %r2, smem;
    red.shared.add.u32 [%r2], %r1;
    red.shared.min.s32 [%r2+4], %r1;
    red.shared.max.u64 [%r2+8], %rd5;
    red.shared.inc.u32 [%r2+16], %r1;
    red.shared.dec.u32 [%r2+20], %r1;
    red.shared.and.b32 [%r2+24], %rb1;
    red.shared.or.b32  [%r2+28], %rb1;
    red.shared.xor.b32 [%r2+32], %rb1;
    red.shared.add.f32 [%r2+64], %f1;
    bar.sync 0;
    ld.shared.u32 %r3, [%r2];
    st.global.u32 [%rd4], %r3;
    ret;
}
"""
    Path("/tmp/test_red.ptx").write_text(ptx)
    r = subprocess.run(
        ["/usr/local/cuda/bin/ptxas", "-arch=sm_120", "/tmp/test_red.ptx", "-o", "/tmp/test_red.cubin"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        print("ptxas error:", r.stderr)
        return
    out = subprocess.check_output(["/usr/local/cuda/bin/cuobjdump", "-sass", "/tmp/test_red.cubin"], text=True)
    print("=== PTX -> SASS (ptxas -arch=sm_120) ===")
    for line in out.splitlines():
        if "RED" in line or "ATOM" in line:
            print(" ", line.strip())


def run_sass(src: str, fn: str, init_bytes: bytes, block: int = 32) -> bytes:
    cubin = assemble(src, arch="sm120", check_deps=False)
    mod = CudaModule(cubin)
    buf = mod.devmem_alloc(len(init_bytes))
    mod.device_write(buf, init_bytes)
    try:
        mod.launch(fn, grid=(1,), block=(block,), args=[buf], shared_mem=0x2000)
        mod.synchronize()
        return mod.device_read(buf, len(init_bytes))
    finally:
        mod.devmem_free(buf)


def probe_redg_int() -> None:
    print("\n=== 1. REDG integer ops, 64-bit, COP, SEM/SCO/PRIVATE ===")
    # Buffer layout: 32 x u32 (128B) + 8 x u64 (64B) = 192B
    init = bytearray(192)
    struct.pack_into("<I", init, 0x00, 0)           # ADD.U32
    struct.pack_into("<i", init, 0x04, 100)         # MIN.S32
    struct.pack_into("<I", init, 0x08, 100)         # MIN.U32
    struct.pack_into("<i", init, 0x0c, -100)        # MAX.S32
    struct.pack_into("<I", init, 0x10, 0)           # MAX.U32
    struct.pack_into("<I", init, 0x14, 0)           # INC.U32 (bound 9)
    struct.pack_into("<I", init, 0x18, 5)           # DEC.U32 (bound 9)
    struct.pack_into("<I", init, 0x1c, 0xFFFFFFFF)  # AND.U32
    struct.pack_into("<I", init, 0x20, 0)           # OR.U32
    struct.pack_into("<I", init, 0x24, 0x12345678)  # XOR.U32
    # COP + SEM/SCO/PRIVATE slots: 0x28..0x4c (10 slots)
    # 64-bit slots at 0x80, 0x88, 0x90
    struct.pack_into("<Q", init, 0x80, 0x100000000)          # ADD.U64
    struct.pack_into("<q", init, 0x88, 1000)                 # MIN.S64
    struct.pack_into("<q", init, 0x90, -1000)                # MAX.S64
    struct.pack_into("<I", init, 0x98, 0)                    # uniform memdesc ADD.U32

    src = """
    #fn k_redg_int(buf<8>) {
        #pragma MAXREG_COUNT(48)
        LDC.64 {R2,R3}, #param(buf);[1:7:{}:1:0]
        LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[4:7:{}:1:0]
        S2R R4, SR_TID.X;[5:7:{}:5:1]
        IADD3 R5, R4, 0x1, RZ;[7:7:{5}:5:1]
        IADD3 R6, R4, -0x10, RZ;[7:7:{5}:5:1]
        MOV R7, 0x9;[7:7:{}:5:1]
        MOV R8, 0x1;[7:7:{}:5:1]
        SHF.L.U32 R9, R8, R4, RZ;[7:7:{5}:5:1]
        LOP3.LUT R10, R9, RZ, RZ, 0x0f;[7:7:{}:5:1]
        // 64-bit values: {R12,R13} = R5 (positive), {R14,R15} = sign_ext(R6)
        MOV R12, R5;[7:7:{}:5:1]
        MOV R13, RZ;[7:7:{}:5:1]
        MOV R14, R6;[7:7:{}:5:1]
        SHF.R.S32.HI R15, RZ, 0x1f, R6;[7:7:{}:5:1]

        REDG.E.ADD.STRONG.GPU [{R2,R3}+0x0], R5;[7:2:{1}:5:1]
        REDG.E.MIN.S32.STRONG.GPU [{R2,R3}+0x4], R6;[7:2:{1}:5:1]
        REDG.E.MIN.STRONG.GPU [{R2,R3}+0x8], R6;[7:2:{1}:5:1]
        REDG.E.MAX.S32.STRONG.GPU [{R2,R3}+0xc], R6;[7:2:{1}:5:1]
        REDG.E.MAX.STRONG.GPU [{R2,R3}+0x10], R6;[7:2:{1}:5:1]
        REDG.E.INC.STRONG.GPU [{R2,R3}+0x14], R7;[7:2:{1}:5:1]
        REDG.E.DEC.STRONG.GPU [{R2,R3}+0x18], R7;[7:2:{1}:5:1]
        REDG.E.AND.STRONG.GPU [{R2,R3}+0x1c], R10;[7:2:{1}:5:1]
        REDG.E.OR.STRONG.GPU [{R2,R3}+0x20], R9;[7:2:{1}:5:1]
        REDG.E.XOR.STRONG.GPU [{R2,R3}+0x24], R5;[7:2:{1}:5:1]

        // COP & SEM/SCO/PRIVATE variants (all ADD.U32 with R8=1 -> 32)
        REDG.E.ADD.EF.STRONG.GPU [{R2,R3}+0x28], R8;[7:2:{1}:5:1]
        REDG.E.ADD.EL.STRONG.GPU [{R2,R3}+0x2c], R8;[7:2:{1}:5:1]
        REDG.E.ADD.LU.STRONG.GPU [{R2,R3}+0x30], R8;[7:2:{1}:5:1]
        REDG.E.ADD.EU.STRONG.GPU [{R2,R3}+0x34], R8;[7:2:{1}:5:1]
        REDG.E.ADD.NA.STRONG.GPU [{R2,R3}+0x38], R8;[7:2:{1}:5:1]
        REDG.E.ADD [{R2,R3}+0x3c], R8;[7:2:{1}:5:1]
        REDG.E.ADD.STRONG.CTA [{R2,R3}+0x40], R8;[7:2:{1}:5:1]
        REDG.E.ADD.STRONG.SYS [{R2,R3}+0x44], R8;[7:2:{1}:5:1]
        REDG.E.ADD.STRONG.GPU.PRIVATE [{R2,R3}+0x48], R8;[7:2:{1}:5:1]

        // 64-bit U64 / S64
        REDG.E.ADD.U64.STRONG.GPU [{R2,R3}+0x80], {R12,R13};[7:2:{1}:5:1]
        REDG.E.MIN.S64.STRONG.GPU [{R2,R3}+0x88], {R14,R15};[7:2:{1}:5:1]
        REDG.E.MAX.S64.STRONG.GPU [{R2,R3}+0x90], {R14,R15};[7:2:{1}:5:1]

        // Uniform memdesc form (0x198e)
        REDG.E.ADD.STRONG.GPU desc[{UR4,UR5}][{R2,R3}+0x98], R8;[7:2:{1,4}:5:1]

        MEMBAR.GPU;[7:7:{2}:5:1]
        EXIT;[7:7:{}:5:0]
    }
    """
    out = run_sass(src, "k_redg_int", bytes(init))
    checks = [
        ("ADD.U32", struct.unpack_from("<I", out, 0x00)[0], 528),
        ("MIN.S32", struct.unpack_from("<i", out, 0x04)[0], -16),
        ("MIN.U32", struct.unpack_from("<I", out, 0x08)[0], 0),
        ("MAX.S32", struct.unpack_from("<i", out, 0x0c)[0], 15),
        ("MAX.U32", struct.unpack_from("<I", out, 0x10)[0], 0xFFFFFFFF),
        ("INC.U32 (mod 10)", struct.unpack_from("<I", out, 0x14)[0], 2),
        ("DEC.U32 (mod 10)", struct.unpack_from("<I", out, 0x18)[0], 3),
        ("AND.U32", struct.unpack_from("<I", out, 0x1c)[0], 0),
        ("OR.U32", struct.unpack_from("<I", out, 0x20)[0], 0xFFFFFFFF),
        ("XOR.U32", struct.unpack_from("<I", out, 0x24)[0], 0x12345658),
        ("COP.EF", struct.unpack_from("<I", out, 0x28)[0], 32),
        ("COP.EL", struct.unpack_from("<I", out, 0x2c)[0], 32),
        ("COP.LU", struct.unpack_from("<I", out, 0x30)[0], 32),
        ("COP.EU", struct.unpack_from("<I", out, 0x34)[0], 32),
        ("COP.NA", struct.unpack_from("<I", out, 0x38)[0], 32),
        ("WEAK", struct.unpack_from("<I", out, 0x3c)[0], 32),
        ("STRONG.CTA", struct.unpack_from("<I", out, 0x40)[0], 32),
        ("STRONG.SYS", struct.unpack_from("<I", out, 0x44)[0], 32),
        ("STRONG.GPU.PRIVATE", struct.unpack_from("<I", out, 0x48)[0], 32),
        ("ADD.U64", struct.unpack_from("<Q", out, 0x80)[0], 0x100000000 + 528),
        ("MIN.S64", struct.unpack_from("<q", out, 0x88)[0], -16),
        ("MAX.S64", struct.unpack_from("<q", out, 0x90)[0], 15),
        ("uniform memdesc", struct.unpack_from("<I", out, 0x98)[0], 32),
    ]
    for name, got, exp in checks:
        ok = "PASS" if got == exp else "FAIL"
        print(f"  {ok} {name:20s}: got={got} exp={exp}")
        assert got == exp, f"{name}: got {got} != {exp}"


def probe_redg_fp() -> None:
    print("\n=== 2. REDG FP ops (F32/FTZ/F32x2/F32x4/F16x2/4/8/BF16x2/4/8/F64 + 16-bit MIN/MAX) ===")
    init = bytearray(256)
    struct.pack_into("<f", init, 0x00, 0.0)       # ADD.F32.RN
    struct.pack_into("<I", init, 0x04, 0)         # ADD.F32.RN denormal
    struct.pack_into("<I", init, 0x08, 0)         # ADD.F32.FTZ.RN denormal
    struct.pack_into("<I", init, 0x0c, 0x49004900)  # MIN.F16x2.RN (+10.0, +10.0)
    struct.pack_into("<I", init, 0x10, 0xc900c900)  # MAX.F16x2.RN (-10.0, -10.0)
    struct.pack_into("<d", init, 0x18, 0.0)       # ADD.F64.RN
    # F32x2 at 0x20 (8B), F32x4 at 0x30 (16B)
    # F16x2 at 0x40 (4B), F16x4 at 0x48 (8B), F16x8 at 0x50 (16B)
    # BF16x2 at 0x60 (4B), BF16x4 at 0x68 (8B), BF16x8 at 0x70 (16B)
    # MIN.BF16x2 at 0x80 (init +10.0, +10.0 -> 0x41204120), MAX.BF16x2 at 0x84 (init -10.0, -10.0 -> 0xc120c120)
    struct.pack_into("<I", init, 0x80, 0x41204120)
    struct.pack_into("<I", init, 0x84, 0xc120c120)
    # NaN test for MIN.F16x2.RN at 0x88: init (+10.0, +10.0), reduce with (NaN=0x7e00, 2.0=0x4000)
    struct.pack_into("<I", init, 0x88, 0x49004900)

    src = """
    #fn k_redg_fp(buf<8>) {
        #pragma MAXREG_COUNT(48)
        LDC.64 {R2,R3}, #param(buf);[1:7:{}:1:0]
        S2R R4, SR_TID.X;[5:7:{}:5:1]
        MOV R7, 0x3fc00000;[7:7:{}:5:1]
        MOV R8, 0x00000001;[7:7:{}:5:1]
        // F64 1.25 = 0x3ff4000000000000
        MOV R10, RZ;[7:7:{}:5:1]
        MOV R11, 0x3ff40000;[7:7:{}:5:1]
        // F32x4 {1.0, 2.0, 3.0, 4.0}
        MOV R12, 0x3f800000;[7:7:{}:5:1]
        MOV R13, 0x40000000;[7:7:{}:5:1]
        MOV R14, 0x40400000;[7:7:{}:5:1]
        MOV R15, 0x40800000;[7:7:{}:5:1]
        // F16x8: 1.0 = 0x3c00 -> 0x3c003c00
        MOV R16, 0x3c003c00;[7:7:{}:5:1]
        MOV R17, 0x3c003c00;[7:7:{}:5:1]
        MOV R18, 0x3c003c00;[7:7:{}:5:1]
        MOV R19, 0x3c003c00;[7:7:{}:5:1]
        // BF16x8: 1.0 = 0x3f80 -> 0x3f803f80
        MOV R20, 0x3f803f80;[7:7:{}:5:1]
        MOV R21, 0x3f803f80;[7:7:{}:5:1]
        MOV R22, 0x3f803f80;[7:7:{}:5:1]
        MOV R23, 0x3f803f80;[7:7:{}:5:1]
        // F16x2 {2.0, -3.0} = {0x4000, 0xc200} -> 0xc2004000
        MOV R24, 0xc2004000;[7:7:{}:5:1]
        // BF16x2 {2.0, -3.0} = {0x4000, 0xc040} -> 0xc0404000
        MOV R25, 0xc0404000;[7:7:{}:5:1]
        // F16x2 {qNaN=0x7e00, 2.0=0x4000} -> 0x40007e00
        MOV R26, 0x40007e00;[7:7:{}:5:1]
        ISETP.EQ.AND P0, PT, R4, RZ, PT;[7:7:{5}:13:1]

        REDG.E.ADD.F32.RN.STRONG.GPU [{R2,R3}+0x0], R7;[7:2:{1}:5:1]
        @P0 REDG.E.ADD.F32.RN.STRONG.GPU [{R2,R3}+0x4], R8;[7:2:{1}:5:1]
        @P0 REDG.E.ADD.F32.FTZ.RN.STRONG.GPU [{R2,R3}+0x8], R8;[7:2:{1}:5:1]
        @P0 REDG.E.MIN.F16x2.RN.STRONG.GPU [{R2,R3}+0xc], R24;[7:2:{1}:5:1]
        @P0 REDG.E.MAX.F16x2.RN.STRONG.GPU [{R2,R3}+0x10], R24;[7:2:{1}:5:1]
        REDG.E.ADD.F64.RN.STRONG.GPU [{R2,R3}+0x18], {R10,R11};[7:2:{1}:5:1]
        REDG.E.ADD.F32x2.RN.STRONG.GPU [{R2,R3}+0x20], {R12,R13};[7:2:{1}:5:1]
        REDG.E.ADD.F32x4.RN.STRONG.GPU [{R2,R3}+0x30], {R12,R13,R14,R15};[7:2:{1}:5:1]
        REDG.E.ADD.F16x2.RN.STRONG.GPU [{R2,R3}+0x40], R16;[7:2:{1}:5:1]
        REDG.E.ADD.F16x4.RN.STRONG.GPU [{R2,R3}+0x48], {R16,R17};[7:2:{1}:5:1]
        REDG.E.ADD.F16x8.RN.STRONG.GPU [{R2,R3}+0x50], {R16,R17,R18,R19};[7:2:{1}:5:1]
        REDG.E.ADD.BF16x2.RN.STRONG.GPU [{R2,R3}+0x60], R20;[7:2:{1}:5:1]
        REDG.E.ADD.BF16x4.RN.STRONG.GPU [{R2,R3}+0x68], {R20,R21};[7:2:{1}:5:1]
        REDG.E.ADD.BF16x8.RN.STRONG.GPU [{R2,R3}+0x70], {R20,R21,R22,R23};[7:2:{1}:5:1]
        @P0 REDG.E.MIN.BF16x2.RN.STRONG.GPU [{R2,R3}+0x80], R25;[7:2:{1}:5:1]
        @P0 REDG.E.MAX.BF16x2.RN.STRONG.GPU [{R2,R3}+0x84], R25;[7:2:{1}:5:1]
        @P0 REDG.E.MIN.F16x2.RN.STRONG.GPU [{R2,R3}+0x88], R26;[7:2:{1}:5:1]

        MEMBAR.GPU;[7:7:{2}:5:1]
        EXIT;[7:7:{}:5:0]
    }
    """
    out = run_sass(src, "k_redg_fp", bytes(init))
    nan_lo, nan_hi = struct.unpack_from("<2H", out, 0x88)
    print(f"  INFO MIN.F16x2.RN with NaN : got=(0x{nan_lo:04x}, 0x{nan_hi:04x})")
    checks = [
        ("ADD.F32.RN", struct.unpack_from("<f", out, 0x00)[0], 48.0),
        ("ADD.F32.RN denorm", struct.unpack_from("<I", out, 0x04)[0], 1),
        ("ADD.F32.FTZ.RN denorm", struct.unpack_from("<I", out, 0x08)[0], 0),
        ("MIN.F16x2.RN", struct.unpack_from("<2H", out, 0x0c), (0x4000, 0xc200)),
        ("MAX.F16x2.RN", struct.unpack_from("<2H", out, 0x10), (0x4000, 0xc200)),
        ("ADD.F64.RN", struct.unpack_from("<d", out, 0x18)[0], 40.0),
        ("ADD.F32x2.RN", struct.unpack_from("<2f", out, 0x20), (32.0, 64.0)),
        ("ADD.F32x4.RN", struct.unpack_from("<4f", out, 0x30), (32.0, 64.0, 96.0, 128.0)),
        ("ADD.F16x2.RN (32.0=0x5000)", struct.unpack_from("<2H", out, 0x40), (0x5000,) * 2),
        ("ADD.F16x4.RN", struct.unpack_from("<4H", out, 0x48), (0x5000,) * 4),
        ("ADD.F16x8.RN", struct.unpack_from("<8H", out, 0x50), (0x5000,) * 8),
        ("ADD.BF16x2.RN (32.0=0x4200)", struct.unpack_from("<2H", out, 0x60), (0x4200,) * 2),
        ("ADD.BF16x4.RN", struct.unpack_from("<4H", out, 0x68), (0x4200,) * 4),
        ("ADD.BF16x8.RN", struct.unpack_from("<8H", out, 0x70), (0x4200,) * 8),
        ("MIN.BF16x2.RN", struct.unpack_from("<2H", out, 0x80), (0x4000, 0xc040)),
        ("MAX.BF16x2.RN", struct.unpack_from("<2H", out, 0x84), (0x4000, 0xc040)),
    ]
    for name, got, exp in checks:
        ok = "PASS" if got == exp else "FAIL"
        print(f"  {ok} {name:28s}: got={got} exp={exp}")
        assert got == exp, f"{name}: got {got} != {exp}"


def probe_reds() -> None:
    print("\n=== 3. REDS (shared atomic reduction: 8 ops, U32/S32/U64/S64, STRIDE X1/X4/X8/X16, uniform) ===")
    init = bytes(256)
    src = """
    #fn k_reds(out<8>) {
        #pragma MAXREG_COUNT(48)
        #pragma SHARED(0x2000)
        LDC.64 {R2,R3}, #param(out);[1:7:{}:1:0]
        S2R R4, SR_TID.X;[5:7:{}:5:1]
        ISETP.EQ.AND P0, PT, R4, RZ, PT;[7:7:{5}:13:1]
        // Lane 0 initializes shared memory slots
        MOV R20, 0x64;[7:7:{}:5:1]
        MOV R21, -0x64;[7:7:{}:5:1]
        MOV R22, 0x5;[7:7:{}:5:1]
        MOV R23, 0xffffffff;[7:7:{}:5:1]
        MOV R24, 0x12345678;[7:7:{}:5:1]
        MOV R34, RZ;[7:7:{}:5:1]
        MOV R35, 0x1;[7:7:{}:5:1]
        MOV R36, 0x3e8;[7:7:{}:5:1]
        MOV R37, RZ;[7:7:{}:5:1]
        MOV R38, -0x3e8;[7:7:{}:5:1]
        MOV R39, 0xffffffff;[7:7:{}:5:1]
        @P0 STS [RZ+0x0], RZ;[7:7:{}:5:1]
        @P0 STS [RZ+0x4], R20;[7:7:{}:5:1]
        @P0 STS [RZ+0x8], R20;[7:7:{}:5:1]
        @P0 STS [RZ+0xc], R21;[7:7:{}:5:1]
        @P0 STS [RZ+0x10], RZ;[7:7:{}:5:1]
        @P0 STS [RZ+0x14], RZ;[7:7:{}:5:1]
        @P0 STS [RZ+0x18], R22;[7:7:{}:5:1]
        @P0 STS [RZ+0x1c], R23;[7:7:{}:5:1]
        @P0 STS [RZ+0x20], RZ;[7:7:{}:5:1]
        @P0 STS [RZ+0x24], R24;[7:7:{}:5:1]
        @P0 STS.64 [RZ+0x40], {R34,R35};[7:7:{}:5:1]
        @P0 STS.64 [RZ+0x48], {R36,R37};[7:7:{}:5:1]
        @P0 STS.64 [RZ+0x50], {R38,R39};[7:7:{}:5:1]
        // Clear stride test areas (0x100, 0x200, 0x400, 0x800)
        SHF.L.U32 R30, R4, 0x4, RZ;[7:7:{5}:5:1]
        STS [R30+0x100], RZ;[7:7:{}:5:1]
        STS [R30+0x200], RZ;[7:7:{}:5:1]
        STS [R30+0x400], RZ;[7:7:{}:5:1]
        STS [R30+0x800], RZ;[7:7:{}:5:1]
        BAR.SYNC 0x0;[7:7:{}:5:1]

        IADD3 R5, R4, 0x1, RZ;[7:7:{5}:5:1]
        IADD3 R6, R4, -0x10, RZ;[7:7:{5}:5:1]
        MOV R7, 0x9;[7:7:{}:5:1]
        MOV R8, 0x1;[7:7:{}:5:1]
        SHF.L.U32 R9, R8, R4, RZ;[7:7:{5}:5:1]
        LOP3.LUT R10, R9, RZ, RZ, 0x0f;[7:7:{}:5:1]
        MOV R12, R5;[7:7:{}:5:1]
        MOV R13, RZ;[7:7:{}:5:1]
        MOV R14, R6;[7:7:{}:5:1]
        SHF.R.S32.HI R15, RZ, 0x1f, R6;[7:7:{}:5:1]

        REDS.ADD [RZ+0x0], R5;[7:2:{}:5:1]
        REDS.MIN.S32 [RZ+0x4], R6;[7:2:{}:5:1]
        REDS.MIN [RZ+0x8], R6;[7:2:{}:5:1]
        REDS.MAX.S32 [RZ+0xc], R6;[7:2:{}:5:1]
        REDS.MAX [RZ+0x10], R6;[7:2:{}:5:1]
        REDS.INC [RZ+0x14], R7;[7:2:{}:5:1]
        REDS.DEC [RZ+0x18], R7;[7:2:{}:5:1]
        REDS.AND [RZ+0x1c], R10;[7:2:{}:5:1]
        REDS.OR [RZ+0x20], R9;[7:2:{}:5:1]
        REDS.XOR [RZ+0x24], R5;[7:2:{}:5:1]
        REDS.ADD.U64 [RZ+0x40], {R12,R13};[7:2:{}:5:1]

        // Stride tests: lane 3 writes R5=4 to [R4.X4+0x100] (0x10c), [R4.X8+0x200] (0x218), [R4.X16+0x400] (0x430)
        // Uniform base UR6=0x800: lane 3 writes R5=4 to [R4.X4+UR6+0x0] (0x80c)
        UMOV UR6, 0x800;[7:7:{}:5:1]
        ISETP.EQ.AND P1, PT, R4, 0x3, PT;[7:7:{5}:13:1]
        @P1 REDS.ADD.X4 [R4+0x100], R5;[7:2:{}:5:1]
        @P1 REDS.ADD.X8 [R4+0x200], R5;[7:2:{}:5:1]
        @P1 REDS.ADD.X16 [R4+0x400], R5;[7:2:{}:5:1]
        @P1 REDS.ADD.X4 [R4+UR6+0x0], R5;[0:2:{}:5:1]

        BAR.SYNC 0x0;[7:7:{0,2}:5:1]
        // Lane 0 copies results to global out
        @P0 LDS R31, [RZ+0x0];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x0], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x4];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x4], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x8];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x8], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0xc];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0xc], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x10];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x10], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x14];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x14], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x18];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x18], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x1c];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x1c], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x20];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x20], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x24];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x24], R31;[7:7:{1,3}:8:0]
        @P0 LDS.64 {R32,R33}, [RZ+0x40];[3:7:{}:5:1]
        @P0 STG.E.64.STRONG.GPU [{R2,R3}+0x40], {R32,R33};[7:7:{1,3}:8:0]
        @P0 LDS.64 {R32,R33}, [RZ+0x48];[3:7:{}:5:1]
        @P0 STG.E.64.STRONG.GPU [{R2,R3}+0x48], {R32,R33};[7:7:{1,3}:8:0]
        @P0 LDS.64 {R32,R33}, [RZ+0x50];[3:7:{}:5:1]
        @P0 STG.E.64.STRONG.GPU [{R2,R3}+0x50], {R32,R33};[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x10c];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x60], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x218];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x64], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x430];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x68], R31;[7:7:{1,3}:8:0]
        @P0 LDS R31, [RZ+0x80c];[3:7:{}:5:1]
        @P0 STG.E.32.STRONG.GPU [{R2,R3}+0x6c], R31;[7:7:{1,3}:8:0]
        EXIT;[7:7:{}:5:0]
    }
    """
    out = run_sass(src, "k_reds", init)
    checks = [
        ("REDS.ADD.U32", struct.unpack_from("<I", out, 0x00)[0], 528),
        ("REDS.MIN.S32", struct.unpack_from("<i", out, 0x04)[0], -16),
        ("REDS.MIN.U32", struct.unpack_from("<I", out, 0x08)[0], 0),
        ("REDS.MAX.S32", struct.unpack_from("<i", out, 0x0c)[0], 15),
        ("REDS.MAX.U32", struct.unpack_from("<I", out, 0x10)[0], 0xFFFFFFFF),
        ("REDS.INC.U32", struct.unpack_from("<I", out, 0x14)[0], 2),
        ("REDS.DEC.U32", struct.unpack_from("<I", out, 0x18)[0], 3),
        ("REDS.AND.U32", struct.unpack_from("<I", out, 0x1c)[0], 0),
        ("REDS.OR.U32", struct.unpack_from("<I", out, 0x20)[0], 0xFFFFFFFF),
        ("REDS.XOR.U32", struct.unpack_from("<I", out, 0x24)[0], 0x12345658),
        ("REDS.ADD.U64", struct.unpack_from("<Q", out, 0x40)[0], 0x100000000 + 528),
        ("STRIDE.X4 (0x10c)", struct.unpack_from("<I", out, 0x60)[0], 4),
        ("STRIDE.X8 (0x218)", struct.unpack_from("<I", out, 0x64)[0], 4),
        ("STRIDE.X16 (0x430)", struct.unpack_from("<I", out, 0x68)[0], 4),
        ("uniform+X4 (0x80c)", struct.unpack_from("<I", out, 0x6c)[0], 4),
    ]
    for name, got, exp in checks:
        ok = "PASS" if got == exp else "FAIL"
        print(f"  {ok} {name:20s}: got={got} exp={exp}")
        assert got == exp, f"{name}: got {got} != {exp}"


def main() -> int:
    run_ptxas_check()
    probe_redg_int()
    probe_redg_fp()
    probe_reds()
    print("\nALL REDG & REDS CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
