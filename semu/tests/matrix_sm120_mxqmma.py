#!/usr/bin/env python3
"""Reproduce 16 GB202 signed block-scaled tensor results, on CPU by default.

The explicit GPU mode uses one 32-thread CTA and a 2 KiB output buffer.
"""
from __future__ import annotations

import struct

from matrix_sm120_sass import execute, main


# A and B are repeated byte values, SA/SB are E8M0 exponents, C and D are FP32.
# A,   B,    SA,  SB,          C,          D measured on GB202.
CASES = (
    (0x40, 0x40, 127, 127, 0x00000000, 0x42000000),
    (0xc0, 0x40, 127, 127, 0x00000000, 0xc2000000),
    (0x80, 0x40, 127, 127, 0x00000000, 0xc2800000),
    (0x80, 0x80, 127, 127, 0x00000000, 0x43000000),
    (0xff, 0x01, 127, 127, 0x00000000, 0xbc000000),
    (0x7f, 0x7f, 127, 127, 0x00000000, 0x42fc0400),
    (0x7f, 0x80, 127, 127, 0x00000000, 0xc2fe0000),
    (0x0d, 0x32, 128, 129, 0xc0000000, 0x421a8000),
    (0x01, 0x7f, 104, 127, 0x3f800000, 0x3f800000),
    (0xff, 0x7f, 104, 127, 0x3f800000, 0x3f7ffffe),
    (0x01, 0x01,   0, 112, 0x00000000, 0x00000001),
    (0xff, 0x01,   0, 111, 0x00000000, 0x00000000),
    (0x40, 0x40, 254, 127, 0x00000000, 0x7f800000),
    (0x00, 0x40, 254, 254, 0x3f800000, 0x3f800000),
    (0x40, 0x40, 255, 127, 0x00000000, 0x7fffffff),
    (0x00, 0x00, 127, 255, 0xff800000, 0x7fffffff),
)


def kernel():
    source = [
        "#fn k(out<8>) {", "    #pragma MAXREG_COUNT(32)",
        "    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:2:0]",
        "    LDC.64 {R6,R7}, #param(out);[0:7:{}:2:0]",
        "    S2R R0, SR_TID.X;[0:7:{}:5:1]",
        "    SHF.L.U32 R1, R0, 2, RZ;[7:7:{0}:5:1]",
        "    IADD3 R8, R6, R1, RZ;[7:7:{}:5:1]",
        "    IADD3 R9, R7, RZ, RZ;[7:7:{}:5:1]",
    ]
    for i, (a, b, sa, sb, c, _) in enumerate(CASES):
        words = [v * 0x01010101 for v in (a, a, a, a, b, b, sa, sb)] + [c] * 4
        for reg, value in enumerate(words, 12):
            wait = "1" if i and reg == 12 else ""
            source.append(f"    MOV R{reg}, 0x{value:x};[7:7:{{{wait}}}:8:1]")
        source.append("    MXQMMA.SF.16832.F32.S2_6.S2_6.E8.1X "
                      "{R24,R25,R26,R27}, {R12,R13,R14,R15}, {R16,R17}, "
                      "{R20,R21,R22,R23}, R18, R19, URZ;[7:7:{}:8:1]")
        source.extend(["    NOP;[7:7:{}:5:1]"] * 16)
        source.append("    STG.E desc[{UR4,UR5}][{R8,R9}+" + str(128 * i)
                      + "], R24;[7:1:{}:8:1]")
    source += ["    EXIT;[7:7:{1}:5:1]", "}"]
    return "\n".join(source)


def run(args, folder):
    data = struct.pack("<I", 0xdeadbeef) * 32 * len(CASES)
    result = execute(args, folder, "mxqmma", kernel(), data)
    for i, case in enumerate(CASES):
        vals = struct.unpack_from("<32I", result, 128 * i)
        if vals != (case[-1],) * 32:
            lane = next(l for l, v in enumerate(vals) if v != case[-1])
            raise RuntimeError(f"MXQMMA case {i} lane {lane} expected "
                               f"0x{case[-1]:08x}, got 0x{vals[lane]:08x}")
    print(f"{len(CASES) * 32} SM120 MXQMMA words matched GB202")


if __name__ == "__main__":
    main(__doc__, run)
