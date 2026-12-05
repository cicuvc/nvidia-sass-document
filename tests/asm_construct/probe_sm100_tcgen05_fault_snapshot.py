#!/usr/bin/env python3
"""B200 tcgen05 fault/TMEM snapshot probe generators.

The first mode intentionally tests the unresolved prerequisite: whether user
SASS can replace the driver-installed ATEXIT_PC after the TMEM allocator has
installed it.  The remaining modes are kept in this file so a failed
prerequisite is reported without accidentally treating a normal-exit handler
success as evidence for an exception path.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import assemble_kernel  # noqa: E402


BRACKET = "[7:7:{}:5:1]"


def _write_test_source(name: str) -> str:
    """Try a user write to ATEXIT_PC, then read it back.

    The output is a UVA host-pinned stage record.  The pre-write marker and
    original handler are committed before the attempted replacement, so a
    write-protection fault cannot erase the control.

    The kernel uses EXIT.NO_ATEXIT so a rejected write is observable even if
    the normal allocator handler would otherwise run.  Deallocation happens
    first because the experiment is not allowed to leave an allocation leak.
    """

    return f"""#fn {name}(out<8>) {{
    #pragma MAXREG_COUNT(80)
    #pragma SHARED(0x1000)
    #pragma AT_ENTRY_FRAGMENT_TMEM_CTA1(1)
    LDC.64 {{R2,R3}}, #param(out);[1:7:{{}}:1:0]
    S2UR UR5, SR_CgaCtaId;[2:7:{{}}:1:0]
    UMOV UR4, 0x400;[7:7:{{}}:1:0]
    ULEA UR5, UR5, UR4, 0x18;[7:7:{{2}}:9:1]
    #!tmem_alloc_1cta(UR5, 32)
    WARPSYNC.ALL;[7:7:{{}}:5:0]

    MOV32I R30, 0x11111111;[7:7:{{}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x00], R30;[7:7:{{1}}:8:0]
    BMOV R20, ATEXIT_PC.LO;[0:7:{{}}:5:1]
    NOP;[7:7:{{0}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x04], R20;[7:7:{{}}:8:0]
    BMOV R21, ATEXIT_PC.HI;[1:7:{{}}:5:1]
    NOP;[7:7:{{1}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x08], R21;[7:7:{{}}:8:0]
    LEPC {{R22,R23}}, #label(custom_handler);[2:7:{{}}:5:1]
    NOP;[7:7:{{2}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x0c], R22;[7:7:{{}}:8:0]
    STG.E.STRONG.SYS [{{R2,R3}}+0x10], R23;[7:7:{{}}:8:0]
    MEMBAR.ALL.SYS;[7:7:{{}}:5:1]
    MOV32I R30, 0x22222222;[7:7:{{}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x14], R30;[7:7:{{}}:8:0]
    MEMBAR.ALL.SYS;[7:7:{{}}:5:1]

    BMOV.64 ATEXIT_PC, {{R22,R23}};[7:7:{{}}:5:1]
    MOV32I R30, 0x33333333;[7:7:{{}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x18], R30;[7:7:{{}}:8:0]
    NOP;[7:7:{{}}:5:1]
    BMOV R24, ATEXIT_PC.LO;[0:7:{{}}:5:1]
    NOP;[7:7:{{0}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x1c], R24;[7:7:{{}}:8:0]
    BMOV R25, ATEXIT_PC.HI;[1:7:{{}}:5:1]
    NOP;[7:7:{{1}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x20], R25;[7:7:{{}}:8:0]
    BMOV.64 ATEXIT_PC, {{R20,R21}};[7:7:{{}}:5:1]
    NOP;[7:7:{{}}:5:1]
    BMOV R26, ATEXIT_PC.LO;[0:7:{{}}:5:1]
    NOP;[7:7:{{0}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x24], R26;[7:7:{{}}:8:0]
    BMOV R27, ATEXIT_PC.HI;[1:7:{{}}:5:1]
    NOP;[7:7:{{1}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x28], R27;[7:7:{{}}:8:0]
    MOV32I R30, 0x44444444;[7:7:{{}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x2c], R30;[7:7:{{}}:8:0]
    MEMBAR.ALL.SYS;[7:7:{{}}:5:1]
    #!tmem_dealloc_1cta(UR5, 32)
    #!tmem_relinquish_alloc_permit_1cta()
    WARPSYNC.ALL;[7:7:{{}}:5:0]
    EXIT.NO_ATEXIT;[7:7:{{}}:5:0]

    #def_label(custom_handler)
    MOV R31, 0xdeadface;[7:7:{{}}:5:1]
    EXIT.NO_ATEXIT;[7:7:{{}}:5:0]
}}"""


def _host_store_source(name: str) -> str:
    """Control for fault-safe host-visible stores on a UVA pinned pointer."""
    return f"""#fn {name}(out<8>) {{
    LDC.64 {{R2,R3}}, #param(out);[0:7:{{}}:1:0]
    MOV32I R4, 0x13572468;[0:7:{{}}:5:1]
    NOP;[7:7:{{0}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x0], R4;[7:7:{{}}:8:0]
    STG.E.STRONG.SYS [{{R2,R3}}+0x4], R4;[7:7:{{}}:8:0]
    NOP;[7:7:{{}}:5:1]
    EXIT.NO_ATEXIT;[7:7:{{}}:5:0]
}}"""


def _handler_normal_source(name: str) -> str:
    """Install a full-64 user handler and exercise it on a normal EXIT."""
    return f"""#fn {name}(out<8>) {{
    #pragma MAXREG_COUNT(80)
    #pragma SHARED(0x1000)
    #pragma AT_ENTRY_FRAGMENT_TMEM_CTA1(1)
    LDC.64 {{R2,R3}}, #param(out);[0:7:{{}}:1:0]
    S2UR UR5, SR_CgaCtaId;[2:7:{{}}:1:0]
    UMOV UR4, 0x400;[7:7:{{}}:1:0]
    ULEA UR5, UR5, UR4, 0x18;[7:7:{{2}}:9:1]
    #!tmem_alloc_1cta(UR5, 32)
    WARPSYNC.ALL;[7:7:{{}}:5:0]

    BMOV R20, ATEXIT_PC.LO;[0:7:{{}}:5:1]
    NOP;[7:7:{{0}}:5:1]
    BMOV R21, ATEXIT_PC.HI;[1:7:{{}}:5:1]
    NOP;[7:7:{{1}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x00], R20;[7:7:{{}}:8:0]
    STG.E.STRONG.SYS [{{R2,R3}}+0x04], R21;[7:7:{{}}:8:0]
    LEPC {{R22,R23}}, #label(custom_handler);[2:7:{{}}:5:1]
    NOP;[7:7:{{2}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x08], R22;[7:7:{{}}:8:0]
    STG.E.STRONG.SYS [{{R2,R3}}+0x0c], R23;[7:7:{{}}:8:0]
    BMOV.64 ATEXIT_PC, {{R22,R23}};[7:7:{{}}:5:1]
    BMOV R24, ATEXIT_PC.LO;[0:7:{{}}:5:1]
    NOP;[7:7:{{0}}:5:1]
    BMOV R25, ATEXIT_PC.HI;[1:7:{{}}:5:1]
    NOP;[7:7:{{1}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x10], R24;[7:7:{{}}:8:0]
    STG.E.STRONG.SYS [{{R2,R3}}+0x14], R25;[7:7:{{}}:8:0]
    MEMBAR.ALL.SYS;[7:7:{{}}:5:1]

    #!tmem_dealloc_1cta(UR5, 32)
    #!tmem_relinquish_alloc_permit_1cta()
    WARPSYNC.ALL;[7:7:{{}}:5:0]
    MOV32I R30, 0x18181818;[7:7:{{}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x18], R30;[7:7:{{0}}:8:0]
    MEMBAR.ALL.SYS;[7:7:{{}}:5:1]
    EXIT;[7:7:{{}}:5:0]

    #def_label(custom_handler)
    LDC.64 {{R2,R3}}, #param(out);[1:7:{{}}:1:0]
    NOP;[7:7:{{1}}:5:1]
    MOV32I R4, 0xa0a0a0a0;[7:7:{{}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x40], R4;[7:7:{{0,1}}:8:0]
    MEMBAR.ALL.SYS;[7:7:{{}}:5:1]
    LDG.E.64.STRONG.SYS {{R20,R21}}, [{{R2,R3}}+0x00];[0:7:{{0,1}}:8:0]
    NOP;[7:7:{{0}}:5:1]
    BMOV.64 ATEXIT_PC, {{R20,R21}};[7:7:{{}}:5:1]
    MOV32I R4, 0xb0b0b0b0;[7:7:{{}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x44], R4;[7:7:{{}}:8:0]
    MEMBAR.ALL.SYS;[7:7:{{}}:5:1]
    MOV32I R4, 0xc0c0c0c0;[7:7:{{}}:5:1]
    STG.E.STRONG.SYS [{{R2,R3}}+0x48], R4;[7:7:{{}}:8:0]
    MEMBAR.ALL.SYS;[7:7:{{}}:5:1]
    EXIT;[7:7:{{}}:5:0]
}}"""


def _desc(addr: int) -> tuple[int, int]:
    """Validated BF16 K-major/no-swizzle descriptor from the AS probes."""
    return (0x10 << 16) | (addr >> 4), 0x4008


def _idesc() -> int:
    # Dense M128N8K16 BF16 x BF16 -> F32, no input-D scaling.
    return (8 << 24) | (1 << 17) | 0x490


def _group(lo: int, count: int) -> str:
    return "{" + ",".join(f"R{i}" for i in range(lo, lo + count)) + "}"


def _snapshot_scan(order: str) -> list[str]:
    columns = list(range(16))
    if order == "reverse":
        columns.reverse()
    lines = [
        "    LDC.64 {R2,R3}, #param(out);[1:7:{}:1:0]",
        "    NOP;[7:7:{1}:5:1]",
        "    MOV32I R4, 0xa0a0a0a0;[7:7:{}:5:1]",
        "    STG.E.STRONG.SYS [{R2,R3}+0x44], R4;[7:7:{0,1}:8:0]",
        "    MEMBAR.ALL.SYS;[7:7:{}:5:1]",
        # Old handler and TMEM base were published by the kernel.
        "    LDG.E.64.STRONG.SYS {R20,R21}, [{R2,R3}+0x00];"
        "[0:7:{0,1}:8:0]",
        "    LDG.E.STRONG.SYS R22, [{R2,R3}+0x20];[2:7:{0,1}:8:0]",
        "    LDG.E.STRONG.SYS R23, [{R2,R3}+0x40];[0:7:{0,1}:8:0]",
        "    NOP;[7:7:{0,2}:5:1]",
        "    ISETP.EQ.AND P6, PT, R23, 0x14141414, PT;"
        "[7:7:{}:13:1]",
        "    @P6 BRA #label(handler_chain_only);[7:7:{}:5:0]",
        "    R2UR UR10, R22;[7:7:{2}:13:1]",
        "    S2R R4, SR_TID.X;[0:7:{2}:5:1]",
        "    IMAD.WIDE.U32 {R8,R9}, R4, 0x40, {R2,R3};[0:7:{0}:5:1]",
        "    IADD3 R8, P5, R8, 0x1000, RZ;[7:7:{0}:5:1]",
        "    IADD3.X R9, R9, RZ, RZ, P5, !PT;[7:7:{}:5:1]",
        "    NOP;[7:7:{}:5:1]",
    ]
    for ordinal, column in enumerate(columns):
        lines += [
            f"    UIADD3 UR11, UPT, UPT, UR10, {column:#x}, URZ;"
            "[7:7:{}:5:1]",
            "    LDTM R40, tmem[UR11];[0:7:{}:1:0]",
            "    NOP;[7:7:{0}:1:0]",
            f"    STG.E.STRONG.SYS [{{R8,R9}}+{ordinal * 4:#x}], R40;"
            "[7:7:{}:8:0]",
            # Persistent per-sample publication makes a partial scan
            # observable even if a later TMEM access faults.  It also
            # perturbs the scan and is recorded as part of the experiment.
            "    MEMBAR.ALL.SYS;[7:7:{}:5:1]",
        ]
    lines += [
        "    MOV32I R4, 0xb0b0b0b0;[7:7:{}:5:1]",
        "    STG.E.STRONG.SYS [{R2,R3}+0x48], R4;[7:7:{}:8:0]",
        "    MEMBAR.ALL.SYS;[7:7:{}:5:1]",
        "    #def_label(handler_chain_only)",
        "    BMOV.64 ATEXIT_PC, {R20,R21};[7:7:{}:5:1]",
        "    MOV32I R4, 0xc0c0c0c0;[7:7:{}:5:1]",
        "    STG.E.STRONG.SYS [{R2,R3}+0x4c], R4;[7:7:{}:8:0]",
        "    MEMBAR.ALL.SYS;[7:7:{}:5:1]",
        "    EXIT;[7:7:{}:5:0]",
    ]
    return lines


def _mma_source(name: str, case: str, handler: bool,
                scan_order: str, a_from_tmem: bool = False) -> str:
    configs = {
        "valid": (0x2800, 0x800, 0x1800, 0x1000, 0x400),
        "fault-a": (0x2800, 0x2000, 0x1800, 0x800, 0x400),
        "fault-b": (0x2800, 0x800, 0x2780, 0x1000, 0x80),
        "fault-b-far": (0x2800, 0x800, 0x4000, 0x0, 0x0),
    }
    if case not in configs:
        raise ValueError(f"unsupported MMA case {case!r}")
    if scan_order not in ("forward", "reverse"):
        raise ValueError("scan_order must be forward or reverse")
    shared, a_base, b_base, a_valid_bytes, b_valid_bytes = configs[case]
    assert a_valid_bytes % 0x800 == 0
    assert b_valid_bytes % 0x10 == 0
    tmem_columns = 512 if a_from_tmem else 32
    shared_decl = 0x2000 if a_from_tmem and case == "valid" else shared
    adesc = _desc(a_base)
    bdesc = _desc(b_base)
    lines = [
        f"#fn {name}(out<8>) {{",
        "    #pragma MAXREG_COUNT(96)",
        f"    #pragma SHARED({shared_decl:#x})",
        "    #pragma NUM_MBARRIERS(1)",
        "    #pragma AT_ENTRY_FRAGMENT_TMEM_CTA1(1)",
        "    LDC.64 {R2,R3}, #param(out);[0:7:{}:1:0]",
        "    S2R R4, SR_TID.X;[1:7:{}:2:0]",
        "    SHR R5, R4, 0x5;[7:7:{1}:5:1]",
        "    LOP3.LUT R6, R4, 0x1f, RZ, 0xc0, !PT;[7:7:{}:5:1]",
        "    SHL R12, R4, 0x4;[7:7:{}:5:1]",
        "    MOV32I R20, 0x3f803f80;[7:7:{}:5:1]",
        "    MOV R21, R20;[7:7:{}:5:1]",
        "    MOV R22, R20;[7:7:{}:5:1]",
        "    MOV R23, R20;[7:7:{}:5:1]",
    ]
    if not a_from_tmem:
        for off in range(0, a_valid_bytes, 0x800):
            lines += [
                f"    STS.128 [R12+{a_base + off:#x}], {{R20,R21,R22,R23}};"
                "[7:7:{}:1:0]"
            ]
    b_threads = b_valid_bytes // 16
    lines += [
        f"    ISETP.LT.U32.AND P4, PT, R4, {b_threads:#x}, PT;"
        "[7:7:{}:13:1]",
        f"    @P4 STS.128 [R12+{b_base:#x}], {{R20,R21,R22,R23}};"
        "[7:7:{}:1:0]",
        "    FENCE.VIEW.ASYNC.S;[7:7:{}:5:1]",
        "    S2UR UR5, SR_CgaCtaId;[2:7:{}:1:0]",
        "    UMOV UR4, 0x400;[7:7:{}:1:0]",
        "    ULEA UR5, UR5, UR4, 0x18;[7:7:{2}:9:1]",
        "    ISETP.NE.AND P0, PT, R5, RZ, PT;[7:7:{}:13:1]",
        "    @P0 BRA #label(setup_wait);[7:7:{}:5:0]",
        f"    #!tmem_alloc_1cta(UR5, {tmem_columns})",
        "    UMOV UR18, 0x600;[7:7:{}:1:0]",
        "    #!mbarrier_init(UR18, 1)",
        "    #def_label(setup_wait)",
        "    WARPSYNC.ALL;[7:7:{}:5:0]",
        "    BAR.SYNC 0;[7:7:{}:5:1]",
        "    LDS R10, [UR5];[0:7:{}:1:0]",
        "    R2UR UR10, R10;[7:7:{0}:13:1]",
        "    UIADD3 UR12, UPT, UPT, UR10, 0x100, URZ;[7:7:{}:5:1]",
        "    UMOV UR20, "
        f"{adesc[0]:#x};[7:7:{{}}:1:0]",
        f"    UMOV UR21, {adesc[1]:#x};[7:7:{{}}:1:0]",
        f"    UMOV UR22, {bdesc[0]:#x};[7:7:{{}}:1:0]",
        f"    UMOV UR23, {bdesc[1]:#x};[7:7:{{}}:1:0]",
        "    UMOV UR14, 0x0;[7:7:{}:1:0]",
        f"    UMOV UR15, {_idesc():#x};[7:7:{{}}:1:0]",
        "    UMOV UR16, 0x0;[7:7:{}:1:0]",
        "    UMOV UR28, 0x0;[7:7:{}:1:0]",
        "    UMOV UR29, 0x0;[7:7:{}:1:0]",
        "    UMOV UR30, 0x0;[7:7:{}:1:0]",
        "    UMOV UR31, 0x0;[7:7:{}:1:0]",
    ]
    # D columns 0..15 are all sentinel 2.0, so columns 8..15 are guards.
    for reg in range(24, 32):
        lines += [f"    MOV32I R{reg}, 0x40000000;[7:7:{{}}:5:1]"]
    lines += [
        f"    STTM.x8 tmem[UR10], {_group(24, 8)};[7:7:{{}}:1:0]",
        f"    STTM.x8 tmem[UR10+0x8], {_group(24, 8)};[7:7:{{}}:1:0]",
        "    FENCE.VIEW.ASYNC.T;[7:7:{}:2:0]",
    ]
    if a_from_tmem:
        for reg in range(24, 32):
            lines += [
                f"    MOV32I R{reg}, 0x3f803f80;[7:7:{{}}:5:1]"
            ]
        lines += [
            f"    STTM.x8 tmem[UR12], {_group(24, 8)};[7:7:{{}}:1:0]",
            "    FENCE.VIEW.ASYNC.T;[7:7:{}:2:0]",
        ]
    lines += [
        "    WARPSYNC.ALL;[7:7:{}:5:0]",
        "    BAR.SYNC 0;[7:7:{}:5:1]",
    ]
    if handler:
        lines += [
            # Publish the allocated TMEM base for the handler.
            "    ISETP.EQ.AND P5, PT, R4, RZ, PT;[7:7:{}:13:1]",
            "    @P5 STG.E.STRONG.SYS [{R2,R3}+0x20], R10;"
            "[7:7:{}:8:0]",
            "    BMOV R20, ATEXIT_PC.LO;[0:7:{}:5:1]",
            "    NOP;[7:7:{0}:5:1]",
            "    BMOV R21, ATEXIT_PC.HI;[1:7:{}:5:1]",
            "    NOP;[7:7:{1}:5:1]",
            "    @P5 STG.E.STRONG.SYS [{R2,R3}+0x00], R20;"
            "[7:7:{0,1}:8:0]",
            "    @P5 STG.E.STRONG.SYS [{R2,R3}+0x04], R21;"
            "[7:7:{0,1}:8:0]",
            "    LEPC {R22,R23}, #label(custom_handler);[2:7:{}:5:1]",
            "    NOP;[7:7:{2}:5:1]",
            "    @P5 STG.E.STRONG.SYS [{R2,R3}+0x08], R22;"
            "[7:7:{2}:8:0]",
            "    @P5 STG.E.STRONG.SYS [{R2,R3}+0x0c], R23;"
            "[7:7:{2}:8:0]",
            "    BMOV.64 ATEXIT_PC, {R22,R23};[7:7:{}:5:1]",
            "    MEMBAR.ALL.SYS;[7:7:{}:5:1]",
        ]
    a_operand = "tmem[UR12]" if a_from_tmem else "gdesc[{UR20,UR21}]"
    mask_operand = "URZ" if a_from_tmem else "UR28"
    lines += [
        "    ISETP.EQ.AND P2, PT, R5, RZ, PT;[7:7:{}:13:1]",
        "    @P2 BRA #label(mma_start);[7:7:{}:5:0]",
        "    BRA #label(mma_done);[7:7:{}:5:0]",
        "    #def_label(mma_start)",
        f"    UTCHMMA.1CTA {a_operand}, gdesc[{{UR22,UR23}}], "
        f"tmem[UR10], tmem[UR14], idesc[{{UR15,UR16}}], {mask_operand}, !UPT;"
        "[7:0:{}:12:1]",
        "    UMOV UR18, 0x600;[7:7:{}:5:1]",
        "    UTCBAR.1CTA [UR18], URZ;[7:0:{}:12:1]",
        "    #!mbarrier_wait(UR18, 0)",
        "    MOV32I R30, 0x14141414;[7:7:{}:5:1]",
        "    STG.E.STRONG.SYS [{R2,R3}+0x40], R30;[7:7:{0}:8:0]",
        "    MEMBAR.ALL.SYS;[7:7:{}:5:1]",
        "    #def_label(mma_done)",
        "    WARPSYNC.ALL;[7:7:{}:5:0]",
        "    BAR.SYNC 0;[7:7:{}:5:1]",
        "    ISETP.LT.U32.AND P3, PT, R5, 0x4, PT;[7:7:{}:13:1]",
        "    @!P3 BRA #label(export_done);[7:7:{}:5:0]",
        # Full 128 x 16 export, including the eight guard columns.
        f"    LDTM.x16 {_group(40, 16)}, tmem[UR10];[2:7:{{}}:1:0]",
        "    IMAD.WIDE.U32 {R8,R9}, R4, 0x40, {R2,R3};"
        "[7:7:{0,1}:5:1]",
        "    IADD3 R8, P5, R8, 0x1000, RZ;[7:7:{}:5:1]",
        "    IADD3.X R9, R9, RZ, RZ, P5, !PT;[7:7:{}:5:1]",
        "    NOP;[7:7:{2}:5:1]",
        f"    STG.E.128.STRONG.SYS [{{R8,R9}}+0x00], {_group(40, 4)};"
        "[7:7:{2}:8:0]",
        f"    STG.E.128.STRONG.SYS [{{R8,R9}}+0x10], {_group(44, 4)};"
        "[7:7:{2}:8:0]",
        f"    STG.E.128.STRONG.SYS [{{R8,R9}}+0x20], {_group(48, 4)};"
        "[7:7:{2}:8:0]",
        f"    STG.E.128.STRONG.SYS [{{R8,R9}}+0x30], {_group(52, 4)};"
        "[7:7:{2}:8:0]",
        "    MEMBAR.ALL.SYS;[7:7:{}:5:1]",
        "    #def_label(export_done)",
        "    MOV32I R30, 0x15151515;[7:7:{}:5:1]",
        "    STG.E.STRONG.SYS [{R2,R3}+0x18], R30;[7:7:{0}:8:0]",
        "    MEMBAR.ALL.SYS;[7:7:{}:5:1]",
        "    WARPSYNC.ALL;[7:7:{}:5:0]",
        "    BAR.SYNC 0;[7:7:{}:5:1]",
        "    ISETP.NE.AND P0, PT, R5, RZ, PT;[7:7:{}:13:1]",
        "    @P0 BRA #label(dealloc_done);[7:7:{}:5:0]",
        f"    #!tmem_dealloc_1cta(UR5, {tmem_columns})",
        "    #!tmem_relinquish_alloc_permit_1cta()",
        "    #def_label(dealloc_done)",
        "    WARPSYNC.ALL;[7:7:{}:5:0]",
        "    BAR.SYNC 0;[7:7:{}:5:1]",
        "    EXIT;[7:7:{}:5:0]",
    ]
    if handler:
        lines += ["    #def_label(custom_handler)"]
        lines += _snapshot_scan(scan_order)
    lines += ["}"]
    return "\n".join(lines)


def source_for(mode: str) -> str:
    name = f"tcgen05_fault_{mode.replace('-', '_')}"
    mma_modes = {
        "valid": ("valid", False, "forward"),
        "fault-a": ("fault-a", False, "forward"),
        "fault-b": ("fault-b", False, "forward"),
        "valid-handler": ("valid", True, "forward"),
        "fault-a-handler-fwd": ("fault-a", True, "forward"),
        "fault-a-handler-rev": ("fault-a", True, "reverse"),
        "fault-b-handler-fwd": ("fault-b", True, "forward"),
        "fault-b-handler-rev": ("fault-b", True, "reverse"),
    }
    if mode in mma_modes:
        return _mma_source(name, *mma_modes[mode])
    if mode == "valid-a-tmem":
        return _mma_source(name, "valid", False, "forward", True)
    if mode == "fault-b-a-tmem":
        return _mma_source(name, "fault-b", False, "forward", True)
    if mode == "fault-b-far-a-tmem":
        return _mma_source(name, "fault-b-far", False, "forward", True)
    if mode == "fault-b-far-a-tmem-handler-fwd":
        return _mma_source(name, "fault-b-far", True, "forward", True)
    if mode == "fault-b-far-a-tmem-handler-rev":
        return _mma_source(name, "fault-b-far", True, "reverse", True)
    if mode == "handler-normal":
        return _handler_normal_source(name)
    if mode == "host-store-test":
        return _host_store_source(name)
    if mode == "write-test":
        return _write_test_source(name)
    raise ValueError(f"unsupported mode {mode!r}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--mode",
        choices=(
            "fault-a",
            "fault-a-handler-fwd",
            "fault-a-handler-rev",
            "fault-b",
            "fault-b-a-tmem",
            "fault-b-far-a-tmem",
            "fault-b-far-a-tmem-handler-fwd",
            "fault-b-far-a-tmem-handler-rev",
            "fault-b-handler-fwd",
            "fault-b-handler-rev",
            "handler-normal",
            "host-store-test",
            "valid",
            "valid-a-tmem",
            "valid-handler",
            "write-test",
        ),
        required=True,
    )
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--source-output", type=Path)
    ns = ap.parse_args()
    source = source_for(ns.mode)
    result = assemble_kernel(source, arch="sm100a", check_deps=True)
    ns.output.parent.mkdir(parents=True, exist_ok=True)
    ns.output.write_bytes(result.code)
    if ns.source_output:
        ns.source_output.write_text(source)
    print(
        f"wrote {ns.output} ({len(result.code)} bytes), "
        f"instructions={len(result.encoded)}, function={result.kernel_name}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
