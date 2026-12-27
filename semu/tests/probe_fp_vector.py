"""Small optional SM120 probe for scalar conversion and MIN/MAX edge cases.

Invoke --measure explicitly to run the kernel. Default only assembles it.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble  # noqa: E402

CASES = [
    (0x7F800001, 0xBF800000),
    (0xFFFFFFFF, 0x7FC00000),
    (0xC0200000, 0xC0200000),
    (0x80000000, 0),
    (0, 0x80000000),
    (0x7F800000, 0x7F800000),
    (0xFF800000, 0x7FC00000),
]
CONVERSIONS = [
    *(f"F2I.{fmt}.F32.TRUNC R11, R8" for fmt in ("S8", "U8", "S16", "U16", "S32", "U32")),
    "F2F.F16.F32 R11, R8", "F2F.BF16.F32 R11, R8",
    "F2F.BF16.F16.H1 R11, R8", "F2F.F16.BF16.H1 R11, R8", "FRND R11, R8",
]
SELECTS = [
    f"FMNMX{mod}.IS_A R11, P0, R8, R9, {pred}"
    for mod, pred in (("", "PT"), ("", "!PT"), (".NAN", "PT"), (".XORSIGN", "PT"))
]


def kernel() -> bytes:
    lines = [
        "#fn fp(a<4>, b<4>, out<8>) {",
        "#pragma MAXREG_COUNT(32)",
        "LDCU.64 {UR4, UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]",
        "LDC.64 {R6, R7}, #param(out);[1:7:{}:1:0]",
        "LDC R8, #param(a);[2:7:{}:1:0]",
        "LDC R9, #param(b);[3:7:{}:1:0]",
        "NOP;[7:7:{0,1,2,3}:8:1]",
    ]

    def store(i, wait):
        return f"STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x{4 * i:x}], R11;[7:5:{{{wait}}}:8:1]"

    for i, op in enumerate(CONVERSIONS):
        lines += [op + ";[4:7:{5}:8:1]", store(i, "4")]
    for j, op in enumerate(SELECTS):
        pos = len(CONVERSIONS) + 2 * j
        lines += [
            op + ";[7:7:{5}:12:1]", store(pos, ""),
            "SEL R11, RZ, 1, !P0;[7:7:{5}:8:1]", store(pos + 1, ""),
        ]
    return assemble("\n".join(lines + ["EXIT;[7:7:{5}:5:0]", "}"]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true")
    args = parser.parse_args()
    cubin = kernel()
    if not args.measure:
        return
    mod = CudaModule(cubin)
    cols = len(CONVERSIONS) + 2 * len(SELECTS)
    out = mod.devmem_alloc(4 * cols)
    try:
        rows = []
        for a, b in CASES:
            mod.launch("fp", grid=(1,), block=(1,), args=[a, b, out])
            mod.synchronize()
            rows.append(struct.unpack(f"<{cols}I", mod.device_read(out, cols * 4)))
        labels = CONVERSIONS + [s for op in SELECTS for s in (op, "P0")]
        for i, name in enumerate(labels):
            print(f"{name:40s}", *(f"{r[i]:08x}" for r in rows))
    finally:
        mod.devmem_free(out)


if __name__ == "__main__":
    main()
