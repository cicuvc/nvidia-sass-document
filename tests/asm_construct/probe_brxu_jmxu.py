#!/usr/bin/env python3
"""Silicon probe for BRXU (0x1958) and JMXU (0x1959) runtime target formulas,
signed offsets, 64-bit URa width, URZ, predication (@Pg & Pp), and divergence
on RTX 5090 (GB202, sm_120).

Verified on RTX 5090 (GB202, sm_120): 14/14 checks PASS:
- BRXU (0x1958): target = next_pc + {URa,URa+1} + off (relative to next_pc = pc + 0x10).
  Verified: {UR6,UR7}=0x10 + off=0 skips 1 inst (proves anchor=next_pc); +0x10 + +0x10 skips 2;
  64-bit negative {UR6,UR7}=-0x10 + off=+0x20 skips 1; {UR6,UR7}=+0x20 + off=-0x10 skips 1;
  backward loop with UR=-0x30 runs 3 iters; URZ reads 0 (+0x10 skips 1); Pp predicate
  (P1=0 falls through, P2=1 branches); divergent @P0 BRXU inside BSSY/BSYNC splits lanes cleanly.
- JMXU (0x1959): target = {URa,URa+1} + off (absolute VA, base from ULEPC).
  Verified: ULEPC + 0x30, (ULEPC+0x20) + 0x20, (ULEPC+0x60) + (-0x10), backward loop (3 iters),
  divergent @P0 JMXU inside BSSY/BSYNC, and JMXU.U uniform cond.
  Scheduling note: UIADD3 -> JMXU requires >5 cycles (stall 5 read stale UR6; 10 cycles passes).
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble  # noqa: E402


def run_kernel(body: list[str], block: int = 32) -> list[int]:
    src = "\n".join([
        "#fn k_test(out<8>) {",
        "    #pragma MAXREG_COUNT(48)",
        "    LDC.64 {R2,R3}, #param(out);[1:7:{}:1:0]",
        "    S2R R4, SR_TID.X;[5:7:{}:5:1]",
        "    IMAD.WIDE.U32 {R10,R11}, R4, 0x4, {R2,R3};[7:7:{1,5}:5:1]",
        "    MOV R20, 0xaaaa0000;[7:7:{}:5:1]",
        *body,
        "    STG.E.32.STRONG.GPU [{R10,R11}], R20;[7:7:{}:8:0]",
        "    EXIT;[7:7:{}:5:0]",
        "}",
    ])
    cubin = assemble(src, arch="sm120", check_deps=False)
    mod = CudaModule(cubin)
    buf = mod.devmem_alloc(block * 4)
    mod.device_write(buf, b"\x00" * (block * 4))
    try:
        mod.launch("k_test", grid=(1,), block=(block,), args=[buf])
        mod.synchronize()
        return list(struct.unpack(f"<{block}I", mod.device_read(buf, block * 4)))
    finally:
        mod.devmem_free(buf)


def check(name: str, got, exp) -> None:
    ok = got == exp
    print(f"  {'PASS' if ok else 'FAIL'} {name:46s}: got={got} exp={exp}")
    assert ok, f"{name}: got {got} != {exp}"


def main() -> int:
    print("=== 1. BRXU (0x1958): target = next_pc + {URa,URa+1} + off ===")

    # 1a. UR6:UR7 = +0x10, off = 0 -> skips 1 instruction (proves anchor = next_pc, not pc)
    v = run_kernel([
        "    UMOV UR6, 0x10;[7:7:{}:5:1]",
        "    UMOV UR7, URZ;[7:7:{}:5:1]",
        "    BRXU {UR6,UR7}, 0x0;[7:7:{}:5:1]",
        "    MOV R20, 0x11111111;[7:7:{}:5:1]",   # +0x00 from next_pc (skipped)
        "    IADD3 R20, R20, 0x1, RZ;[7:7:{}:5:1]",  # +0x10 from next_pc (target)
    ])
    check("BRXU {UR6,UR7}=0x10, off=0 (anchor=next_pc)", hex(v[0]), hex(0xaaaa0001))

    # 1b. UR6:UR7 = +0x10, off = +0x10 -> skips 2 instructions (next_pc + 0x20)
    v = run_kernel([
        "    UMOV UR6, 0x10;[7:7:{}:5:1]",
        "    UMOV UR7, URZ;[7:7:{}:5:1]",
        "    BRXU {UR6,UR7}, 0x10;[7:7:{}:5:1]",
        "    MOV R20, 0x11111111;[7:7:{}:5:1]",   # skipped
        "    MOV R20, 0x22222222;[7:7:{}:5:1]",   # skipped
        "    IADD3 R20, R20, 0x2, RZ;[7:7:{}:5:1]",  # target
    ])
    check("BRXU {UR6,UR7}=0x10, off=0x10 (skip 2)", hex(v[0]), hex(0xaaaa0002))

    # 1c. UR6:UR7 = -0x10 (64-bit sign-ext), off = +0x20 -> skips 1 instruction (next_pc + 0x10)
    v = run_kernel([
        "    UMOV UR6, -0x10;[7:7:{}:5:1]",
        "    UMOV UR7, -0x1;[7:7:{}:5:1]",
        "    BRXU {UR6,UR7}, 0x20;[7:7:{}:5:1]",
        "    MOV R20, 0x11111111;[7:7:{}:5:1]",   # skipped
        "    IADD3 R20, R20, 0x3, RZ;[7:7:{}:5:1]",  # target
    ])
    check("BRXU {UR6,UR7}=-0x10 (64b), off=+0x20", hex(v[0]), hex(0xaaaa0003))

    # 1d. UR6:UR7 = +0x20, off = -0x10 (negative immediate!) -> skips 1 instruction
    v = run_kernel([
        "    UMOV UR6, 0x20;[7:7:{}:5:1]",
        "    UMOV UR7, URZ;[7:7:{}:5:1]",
        "    BRXU {UR6,UR7}, -0x10;[7:7:{}:5:1]",
        "    MOV R20, 0x11111111;[7:7:{}:5:1]",   # skipped
        "    IADD3 R20, R20, 0x4, RZ;[7:7:{}:5:1]",  # target
    ])
    check("BRXU {UR6,UR7}=+0x20, off=-0x10 (neg imm)", hex(v[0]), hex(0xaaaa0004))

    # 1e. Backward loop via BRXU: loop 3 times using negative total offset (-0x30)
    v = run_kernel([
        "    MOV R20, RZ;[7:7:{}:5:1]",
        "    UMOV UR6, -0x30;[7:7:{}:5:1]",
        "    UMOV UR7, -0x1;[7:7:{}:5:1]",
        "    IADD3 R20, R20, 0x1, RZ;[7:7:{}:5:1]",     # loop_top (pc - 0x20 from BRXU, -0x30 from next_pc)
        "    ISETP.LT.AND P0, PT, R20, 0x3, PT;[7:7:{}:13:1]",
        "    @P0 BRXU {UR6,UR7}, 0x0;[7:7:{}:5:1]",
    ])
    check("BRXU backward loop (UR=-0x30, 3 iters)", v[0], 3)

    # 1f. BRXU URZ, +0x10 -> URZ reads 0, skips 1 instruction
    v = run_kernel([
        "    BRXU URZ, 0x10;[7:7:{}:5:1]",
        "    MOV R20, 0x11111111;[7:7:{}:5:1]",
        "    IADD3 R20, R20, 0x5, RZ;[7:7:{}:5:1]",
    ])
    check("BRXU URZ, +0x10 (URZ=0)", hex(v[0]), hex(0xaaaa0005))

    # 1g. BRXU with non-PT Pp predicate (P1=0 suppresses, P1=1 takes)
    v = run_kernel([
        "    ISETP.EQ.AND P1, PT, R4, 0x99, PT;[7:7:{}:13:1]",  # P1=0
        "    ISETP.LT.AND P2, PT, R4, 0x20, PT;[7:7:{}:13:1]",  # P2=1
        "    UMOV UR6, 0x10;[7:7:{}:5:1]",
        "    UMOV UR7, URZ;[7:7:{}:5:1]",
        "    BRXU P1, {UR6,UR7}, 0x0;[7:7:{}:5:1]",   # P1=0 -> NOT taken
        "    IADD3 R20, R20, 0x10, RZ;[7:7:{}:5:1]",  # executed!
        "    BRXU P2, {UR6,UR7}, 0x0;[7:7:{}:5:1]",   # P2=1 -> taken
        "    IADD3 R20, R20, 0x20, RZ;[7:7:{}:5:1]",  # skipped!
    ])
    check("BRXU Pp predicate (P1=0 fall, P2=1 take)", hex(v[0]), hex(0xaaaa0010))

    # 1h. Divergent @P0 BRXU inside BSSY/BSYNC
    v = run_kernel([
        "    ISETP.LT.AND P0, PT, R4, 0x10, PT;[7:7:{}:13:1]",
        "    UMOV UR6, 0x10;[7:7:{}:5:1]",
        "    UMOV UR7, URZ;[7:7:{}:5:1]",
        "    BSSY B0, #label(j_brxu);[7:7:{}:5:1]",
        "    @P0 BRXU {UR6,UR7}, 0x0;[7:7:{}:5:1]",
        "    MOV R20, 0x11110000;[7:7:{}:5:1]",       # lanes 16..31 only
        "    BSYNC B0;[7:7:{}:5:1]",
        "    #def_label(j_brxu)",
    ])
    check("Divergent @P0 BRXU (L0 skip, L16 fall)", (hex(v[0]), hex(v[16])), (hex(0xaaaa0000), hex(0x11110000)))

    print("\n=== 2. JMXU (0x1959): target = {URa,URa+1} + off (ABSOLUTE) ===")

    # 2a. ULEPC + positive off
    v = run_kernel([
        "    ULEPC {UR6,UR7};[7:7:{}:5:1]",           # B + 0x00
        "    JMXU {UR6,UR7}, 0x30;[7:7:{}:5:1]",      # B + 0x10 -> lands at B + 0x30
        "    MOV R20, 0x11111111;[7:7:{}:5:1]",       # B + 0x20 (skipped)
        "    IADD3 R20, R20, 0x6, RZ;[7:7:{}:5:1]",   # B + 0x30 (target)
    ])
    check("JMXU ULEPC + 0x30 (absolute)", hex(v[0]), hex(0xaaaa0006))

    # 2b. ULEPC + UR6 increment (+0x20) + positive off (+0x20) = B + 0x40
    v = run_kernel([
        "    ULEPC {UR6,UR7};[7:7:{}:5:1]",           # B + 0x00
        "    UIADD3 UR6, UR6, 0x20, URZ;[7:7:{}:5:1]",# B + 0x10 (low 32b add; safe unless 4GiB wrap)
        "    JMXU {UR6,UR7}, 0x20;[7:7:{}:5:1]",      # B + 0x20 -> lands at B + 0x40
        "    MOV R20, 0x11111111;[7:7:{}:5:1]",       # B + 0x30 (skipped)
        "    IADD3 R20, R20, 0x7, RZ;[7:7:{}:5:1]",   # B + 0x40 (target)
    ])
    check("JMXU (ULEPC+0x20) + off(+0x20)", hex(v[0]), hex(0xaaaa0007))

    # 2c. ULEPC + UR6 increment (+0x50) + NEGATIVE off (-0x10) = B + 0x40
    print("  running 2c...", flush=True)
    v = run_kernel([
        "    ULEPC {UR6,UR7};[7:7:{}:5:1]",           # B + 0x00
        "    NOP;[7:7:{}:5:1]",                       # B + 0x10
        "    UIADD3 UR6, UR6, 0x60, URZ;[7:7:{}:5:1]",# B + 0x20
        "    NOP;[7:7:{}:5:1]",                       # B + 0x30
        "    JMXU {UR6,UR7}, -0x10;[7:7:{}:5:1]",     # B + 0x40 -> lands at B + 0x50? Wait: B+0x60-0x10 = B+0x50!
        "    IADD3 R20, R20, 0x8, RZ;[7:7:{}:5:1]",   # B + 0x50 (target if -0x10 works!)
    ])
    check("JMXU (ULEPC+0x60) + off(-0x10)", hex(v[0]), hex(0xaaaa0008))

    # 2d. Backward loop via JMXU (ULEPC at loop top, JMXU {UR6,UR7}, 0x10)
    print("  running 2d...", flush=True)
    v = run_kernel([
        "    MOV R20, RZ;[7:7:{}:5:1]",
        "    ULEPC {UR6,UR7};[7:7:{}:5:1]",           # B + 0x00
        "    IADD3 R20, R20, 0x1, RZ;[7:7:{}:5:1]",   # B + 0x10 (loop target)
        "    ISETP.LT.AND P0, PT, R20, 0x3, PT;[7:7:{}:13:1]",
        "    @P0 JMXU {UR6,UR7}, 0x10;[7:7:{}:5:1]",  # jumps back to B + 0x10
    ])
    check("JMXU backward loop (3 iters)", v[0], 3)

    # 2e. Divergent @P0 JMXU inside BSSY/BSYNC + JMXU.U
    print("  running 2e...", flush=True)
    v = run_kernel([
        "    ISETP.LT.AND P0, PT, R4, 0x10, PT;[7:7:{}:13:1]",
        "    ULEPC {UR6,UR7};[7:7:{}:5:1]",           # B + 0x00
        "    BSSY B0, #label(j_jmxu);[7:7:{}:5:1]",   # B + 0x10
        "    @P0 JMXU {UR6,UR7}, 0x40;[7:7:{}:5:1]",  # B + 0x20 -> B + 0x40 (BSYNC)
        "    MOV R20, 0x22220000;[7:7:{}:5:1]",       # B + 0x30 (lanes 16..31 only)
        "    BSYNC B0;[7:7:{}:5:1]",                  # B + 0x40
        "    #def_label(j_jmxu)",
    ])
    check("Divergent @P0 JMXU (L0 jump, L16 fall)", (hex(v[0]), hex(v[16])), (hex(0xaaaa0000), hex(0x22220000)))

    # 2f. JMXU.U (uniform cond)
    print("  running 2f...", flush=True)
    v = run_kernel([
        "    ULEPC {UR6,UR7};[7:7:{}:5:1]",           # B + 0x00
        "    JMXU.U {UR6,UR7}, 0x30;[7:7:{}:5:1]",    # B + 0x10 -> B + 0x30
        "    MOV R20, 0x11111111;[7:7:{}:5:1]",       # B + 0x20 (skipped)
        "    IADD3 R20, R20, 0x9, RZ;[7:7:{}:5:1]",   # B + 0x30 (target)
    ])
    check("JMXU.U {UR6,UR7}, 0x30", hex(v[0]), hex(0xaaaa0009))

    print("\nALL BRXU & JMXU CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
