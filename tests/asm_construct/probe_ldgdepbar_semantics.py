#!/usr/bin/env python3
"""Silicon probe for LDGDEPBAR + LDGSTS semantics under empty commits,
predication, warp divergence, and multi-scoreboard / SB7 interactions (SM120).

Measured on RTX 5090 (GB202, sm_120, 11 reps median):
- empty_alone (LE 0): issue=11, wait=45 cyc (MIO round-trip; no hang)
- slow+1_empty: LE 0=629, LE 1=628, LE 2=10 cyc (empty commit pushes FIFO record)
- slow+3_empty: LE 0..3=614..620, LE 4=10 cyc (+1 group per empty LDGDEPBAR)
- slow+@!PT_commit: LE 0=629, LE 1=626, LE 2=10 cyc (guard predicate ignored)
- slow+@P1(false)_commit: LE 0=628, LE 1=626, LE 2=10 cyc (dynamic all-false ignored)
- @P0_LDGSTS + @!P0_LDGDEPBAR: LE 0=490 (L0=0xcafebabe, L16=0xdead0000), LE 1=10 cyc
- conv_copy + div_2x_commit: LE 0=584, LE 1=581, LE 2=10 cyc (2 groups on SB0)
- split_sb (@P0 SB0 + @!P0 SB1): SB0 LE 0=626, SB1 LE 0=627, SB1 LE 1=10 cyc
- copy + commit(SB7) + commit(SB0): LE 0=628 cyc (SB7 does not clear older copies)
- @!PT / @P1(false) DEPBAR.LE SB0, 0: wait=633 cyc (guard predicate ignored)
- commit_BEFORE_copy (LE 0): wait=17 cyc, L0=0xdead0000 (only older copies bound)
- req={0} wait (NOP;[7:7:{0}:5:1]): wait=636 cyc, L0=0xcafebabe (identical to LE 0)
"""

from __future__ import annotations

import statistics
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble  # noqa: E402

MAGIC = 0xCAFEBABE


def slow_copy(slot: int, pred: str = "", copies: int = 8) -> list[str]:
    pfx = f"    @{pred} LDGSTS" if pred else "    LDGSTS"
    out = []
    for j in range(copies):
        # Scattered 128B lines per lane so copy takes ~350+ cycles
        out.append(
            f"{pfx}.E.32 [R30+0x{(slot * 8 + j) * 0x80:x}], "
            f"desc[{{UR4,UR5}}][{{R20,R21}}+0x{(slot * 16 + j) * 0x2000:x}];"
            "[7:2:{}:1:1]"
        )
    return out


def build_kernel(body: list[str], wait_inst: str) -> str:
    return "\n".join([
        "#fn probe_ldgdepbar(out<8>, src<8>) {",
        "    #pragma MAXREG_COUNT(48)",
        "    #pragma SHARED(0x4000)",
        "    LDC.64 {R2,R3}, #param(out);[1:7:{}:1:0]",
        "    LDC.64 {R6,R7}, #param(src);[2:7:{}:1:0]",
        "    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[4:7:{}:1:0]",
        "    S2R R4, SR_TID.X;[5:7:{}:5:1]",
        "    IMAD.WIDE.U32 {R10,R11}, R4, 0x20, {R2,R3};[7:7:{1,5}:5:1]",
        "    IMAD.WIDE.U32 {R20,R21}, R4, 0x80, {R6,R7};[7:7:{2,5}:5:1]",
        "    SHF.L.U32 R30, R4, 0x2, RZ;[7:7:{5}:5:1]",
        "    ISETP.LT.AND P0, PT, R4, 0x10, PT;[7:7:{5}:13:1]",
        # Poison smem slot 0 with 0xDEAD0000 before starting
        "    MOV R12, 0xdead0000;[7:7:{}:5:1]",
        "    STS [R30], R12;[7:7:{}:5:1]",
        "    BAR.SYNC 0x0;[7:7:{}:5:1]",
        "    CS2R {R24,R25}, SR_CLOCKLO;[7:7:{4}:5:0]",
        *body,
        "    CS2R {R26,R27}, SR_CLOCKLO;[7:7:{}:5:0]",
        f"    {wait_inst}",
        "    CS2R {R28,R29}, SR_CLOCKLO;[7:7:{}:5:0]",
        "    LDS R14, [R30];[3:7:{}:5:1]",
        "    DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]",
        "    DEPBAR.LE SB1, 0x0;[7:7:{}:5:1]",
        "    CS2R {R32,R33}, SR_CLOCKLO;[7:7:{3}:5:0]",
        "    STG.E.64.STRONG.GPU [{R10,R11}], {R24,R25};[7:7:{}:8:0]",
        "    STG.E.64.STRONG.GPU [{R10,R11}+0x8], {R26,R27};[7:7:{}:8:0]",
        "    STG.E.64.STRONG.GPU [{R10,R11}+0x10], {R28,R29};[7:7:{}:8:0]",
        "    STG.E.32.STRONG.GPU [{R10,R11}+0x18], R14;[7:7:{}:8:0]",
        "    STG.E.32.STRONG.GPU [{R10,R11}+0x1c], R32;[7:7:{}:8:0]",
        "    EXIT;[7:7:{}:5:0]",
        "}",
    ])


def run_case(name: str, body: list[str], wait_inst: str, reps: int = 11) -> tuple[float, float, int, int]:
    cubin = assemble(build_kernel(body, wait_inst), arch="sm120", check_deps=False)
    mod = CudaModule(cubin)
    out = mod.devmem_alloc(32 * 32)
    stride = 0x80000  # 512 KiB per rep -> cold lines
    src = mod.devmem_alloc(reps * stride)
    mod.devmem_set(src, MAGIC, reps * stride // 4)
    issues, waits = [], []
    lane0_val = 0
    lane16_val = 0
    try:
        for rep in range(reps):
            mod.launch("probe_ldgdepbar", grid=(1,), block=(32,),
                       args=[out, src + rep * stride], shared_mem=0x4000)
            mod.synchronize()
            raw = mod.device_read(out, 32 * 32)
            t0, ti, tw, v0, _ = struct.unpack_from("<QQQII", raw, 0)
            _, _, _, v16, _ = struct.unpack_from("<QQQII", raw, 16 * 32)
            issues.append(ti - t0)
            waits.append(tw - ti)
            lane0_val = v0
            lane16_val = v16
    finally:
        mod.devmem_free(src)
        mod.devmem_free(out)
    med_i = statistics.median(issues)
    med_w = statistics.median(waits)
    print(f"{name:42s} | issue={med_i:6.0f} | wait={med_w:6.0f} | L0=0x{lane0_val:08x} L16=0x{lane16_val:08x}")
    return med_i, med_w, lane0_val, lane16_val


def main() -> int:
    print("=== 1. Empty LDGDEPBAR (no prior LDGSTS) ===")
    run_case("empty_alone (LE 0)", ["    LDGDEPBAR;[0:7:{}:1:1]"], "DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]")

    print("\n=== 2. Empty LDGDEPBAR after 1 slow group ===")
    body_e1 = [*slow_copy(0), "    LDGDEPBAR;[0:7:{}:1:1]", "    LDGDEPBAR;[0:7:{}:1:1]"]
    for th in (0, 1, 2):
        run_case(f"slow+1_empty (LE {th})", body_e1, f"DEPBAR.LE SB0, 0x{th:x};[7:7:{{}}:5:1]")

    print("\n=== 3. Three empty LDGDEPBARs after 1 slow group ===")
    body_e3 = [*slow_copy(0), "    LDGDEPBAR;[0:7:{}:1:1]"] + ["    LDGDEPBAR;[0:7:{}:1:1]"] * 3
    for th in (0, 1, 2, 3, 4):
        run_case(f"slow+3_empty (LE {th})", body_e3, f"DEPBAR.LE SB0, 0x{th:x};[7:7:{{}}:5:1]")

    print("\n=== 4. Predicated-off @!PT LDGDEPBAR after 1 slow group ===")
    body_poff = [*slow_copy(0), "    LDGDEPBAR;[0:7:{}:1:1]", "    @!PT LDGDEPBAR;[0:7:{}:1:1]"]
    for th in (0, 1, 2):
        run_case(f"slow+@!PT_commit (LE {th})", body_poff, f"DEPBAR.LE SB0, 0x{th:x};[7:7:{{}}:5:1]")

    print("\n=== 5. Cross-half predicated: @P0 LDGSTS then @!P0 LDGDEPBAR ===")
    body_xh = [*slow_copy(0, pred="P0"), "    @!P0 LDGDEPBAR;[0:7:{}:1:1]"]
    for th in (0, 1):
        run_case(f"@P0_LDGSTS + @!P0_LDGDEPBAR (LE {th})", body_xh, f"DEPBAR.LE SB0, 0x{th:x};[7:7:{{}}:5:1]")

    print("\n=== 6. Converged LDGSTS + divergent double LDGDEPBAR (same SB0) ===")
    body_div2 = [
        *slow_copy(0),
        "    BSSY B0, #label(j0);[7:7:{}:5:1]",
        "    @P0 BRA #label(t0);[7:7:{}:5:1]",
        "    LDGDEPBAR;[0:7:{}:1:1]",
        "    BRA #label(s0);[7:7:{}:5:1]",
        "    #def_label(t0)",
        "    LDGDEPBAR;[0:7:{}:1:1]",
        "    #def_label(s0)",
        "    BSYNC B0;[7:7:{}:5:1]",
        "    #def_label(j0)",
    ]
    for th in (0, 1, 2):
        run_case(f"conv_copy + div_2x_commit (LE {th})", body_div2, f"DEPBAR.LE SB0, 0x{th:x};[7:7:{{}}:5:1]")

    print("\n=== 7. Converged LDGSTS + @P0 commit(SB0) + @!P0 commit(SB1) ===")
    body_split_sb = [
        *slow_copy(0),
        "    @P0 LDGDEPBAR;[0:7:{}:1:1]",
        "    @!P0 LDGDEPBAR;[1:7:{}:1:1]",
    ]
    run_case("split_sb: wait SB0 LE 0", body_split_sb, "DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]")
    run_case("split_sb: wait SB1 LE 0", body_split_sb, "DEPBAR.LE SB1, 0x0;[7:7:{}:5:1]")
    run_case("split_sb: wait SB1 LE 1", body_split_sb, "DEPBAR.LE SB1, 0x1;[7:7:{}:5:1]")

    print("\n=== 8. LDGDEPBAR[wr=SB7] (no scoreboard) steal test ===")
    body_sb7 = [
        *slow_copy(0),
        "    LDGDEPBAR;[7:7:{}:1:1]",
        "    LDGDEPBAR;[0:7:{}:1:1]",
    ]
    run_case("copy + commit(SB7) + commit(SB0) LE 0", body_sb7, "DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]")

    print("\n=== 9. Predicated DEPBAR.LE (@!PT vs @P0 vs @P1-all-false) ===")
    body_1 = [*slow_copy(0), "    LDGDEPBAR;[0:7:{}:1:1]"]
    run_case("@!PT DEPBAR.LE SB0, 0", body_1, "@!PT DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]")
    run_case("@P0  DEPBAR.LE SB0, 0", body_1, "@P0 DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]")
    run_case("PT   DEPBAR.LE SB0, 0", body_1, "DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]")

    print("\n=== 10. Dynamically all-false @P1 LDGDEPBAR and @P1 DEPBAR.LE ===")
    body_p1_commit = [
        "    ISETP.EQ.AND P1, PT, R4, 0x99, PT;[7:7:{}:13:1]",
        *slow_copy(0),
        "    LDGDEPBAR;[0:7:{}:1:1]",
        "    @P1 LDGDEPBAR;[0:7:{}:1:1]",
    ]
    for th in (0, 1, 2):
        run_case(f"slow+@P1(false)_commit (LE {th})", body_p1_commit, f"DEPBAR.LE SB0, 0x{th:x};[7:7:{{}}:5:1]")
    body_p1_dep = [
        "    ISETP.EQ.AND P1, PT, R4, 0x99, PT;[7:7:{}:13:1]",
        *slow_copy(0),
        "    LDGDEPBAR;[0:7:{}:1:1]",
    ]
    run_case("@P1(false) DEPBAR.LE SB0, 0", body_p1_dep, "@P1 DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]")

    print("\n=== 11. Ordering (commit BEFORE copy) & req={0} equivalence ===")
    body_before = ["    LDGDEPBAR;[0:7:{}:1:1]", *slow_copy(0)]
    run_case("commit_BEFORE_copy (LE 0)", body_before, "DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]")
    run_case("req={0} wait (NOP;[7:7:{0}:5:1])", body_1, "NOP;[7:7:{0}:5:1]")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
