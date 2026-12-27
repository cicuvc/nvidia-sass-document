"""Optional SM120 measurement of packed instructions. A normal test uses only CPU.

Run from the repository root with CUDA_VISIBLE_DEVICES pointing at one SM120
device. The default compares the hardware results against packed_oracle.inc.
Use --dry-run for CPU-only assembly and --update to regenerate the fixture.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import assemble, assemble_flat, CudaModule  # noqa: E402

ORACLE = Path(__file__).with_name("packed_oracle.inc")

# (Ra, Rb, Rc) bit patterns, then one instruction per output word.
BATCHES = [
    ([
        (0x40004000, 0x42004200, 0xc900c900),
        (0x45004500, 0x40004000, 0x00000000),
        (0x45004000, 0x47004200, 0x44003c00),
        (0x45004000, 0x40004200, 0x44003c00),
        (0x40004500, 0x42004000, 0x44003c00),
        (0x80000000, 0x00008000, 0x80000000),
        (0x00018001, 0x7c003c00, 0x00008000),
        (0x80008000, 0x3c003c00, 0x80008000),
        (0x7e008001, 0x3c007c00, 0x00008000),
        (0x7f817fc0, 0x7c007e00, 0x00000000),
        (0x3f813f81, 0x3fc03fc0, 0x00018001),
        (0x3f833f83, 0x3fc03fc0, 0x00018001),
    ], [
        "HSETP2.LT.AND.H_AND P0, P1, R8, R9, PT",
        "HSETP2.LT.OR.H_AND P0, P1, R8, R9, PT",
        "HSETP2.LT.XOR.H_AND P0, P1, R8, R9, PT",
        "HFMA2.RELU R11, R8, R9, R10",
        "HFMA2.SAT R11, R8, R9, R10",
        "HFMA2.FMZ R11, R8, R9, R10",
        "HFMA2.FTZ R11, R8, R9, R10",
        "HFMA2 R11, R8, R9, R10",
        "HFMA2 R11, R8, R9.H0_H0, 0f44003c00",
        "HADD2.F32 R11, -RZ, R9.H1_H1",
        "HADD2 R11, R8, R9",
        "HMUL2 R11, R8, R9",
        "HMNMX2.NAN R11, R8, R9, !PT",
        "HSET2.BF16_V2.LT.AND.BF R11, R8, R9, PT",
        "HFMA2.BF16_V2 R11, R8, R9, R10",
    ]),
    ([
        (0x3f800000, 0x40000000, 0xaabbcc7f),
        (0x7f800000, 0xff800000, 0xaabbcc7f),
        (0x7fc00000, 0xffc00000, 0xaabbcc7f),
        (0x7fffffff, 0xffffffff, 0xaabbcc7f),
        (0x80000000, 0x00000000, 0xaabbcc7f),
        (0x40400000, 0x41008000, 0xaabbcc7f),
        (0x3f000000, 0x3f803838, 0xaabbcc80),
        (0x3e800000, 0x3e003c40, 0xaabbcc7e),
        (0x3c000000, 0x3b000001, 0xaabbcc7f),
        (0x3ba00000, 0x3f809709, 0xaabbcc7f),
        (0x007fffff, 0x00008001, 0xaabbcc7f),
        (0xbf800000, 0xc0000000, 0xaabbcc7f),
        (0xc0000000, 0xc0807e7d, 0xaabbcc7f),
        (0x43000000, 0xc4007f7c, 0xaabbcc7f),
        (0x3fc00000, 0xc0200000, 0xaabbcc7f),
        (0x40000000, 0x40001000, 0xaabbcc7f),
        (0x3f800000, 0x3f801000, 0xaabbcc7f),
        (0x3f800000, 0x3f803000, 0xaabbcc7f),
        (0x36a00000, 0x37000003, 0xaabbcc7f),
        (0x7f7fffff, 0xff7f4242, 0xaabbcc7f),
        (0x3f800000, 0x3f803838, 0xaabbcc7f),
    ], [
        "F2IP.S8.F32.ROUND.H0 R11, R8, R9, R10",
        "F2IP.U8.F32.TRUNC.H1 R11, R8, R9, R10",
        "F2IP.S8.F32.ROUND.NTZ.H0 R11, R8, R9, R10",
        "F2FP.F16.F32.PACK_AB R11, R8, R9",
        "F2FP.BF16.F32.PACK_AB R11, R8, R9",
        "F2FP.BF16.F32.PACK_AB.RZ R11, R8, R9",
        "F2FP.TF32.F32.PACK_B R11, R9",
        "F2FP.SATFINITE.E4M3.F32.PACK_AB_MERGE_C.H0 R11, R8, R9, R10",
        "F2FP.E5M2.F16.UNPACK_B_MERGE_C.H1 R11, R9, R10",
        "F2FP.F16.E4M3.UNPACK_B.H0 R11, R9",
        "F2FP.F16.E5M2.UNPACK_B.H0 R11, R9",
        "F2FP.SATFINITE.E2M1.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.F16.E2M1.UNPACK_B.B0 R11, R9",
        "F2FP.SATFINITE.E2M3.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.SATFINITE.E3M2.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.SATFINITE.E8.F32.PACK_AB_MERGE_C.RP R11, R8, R9, R10",
        "F2FP.SATFINITE.E8.F32.PACK_AB_MERGE_C.RZ R11, R8, R9, R10",
        "F2FP.BF16.E8.UNPACK_B.H0 R11, R9",
        "F2FP.SATFINITE.E0M3.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.F16.E0M3.UNPACK_B.B0 R11, R9",
        "F2FP.SATFINITE.E3M4.F32.PACK_AB_MERGE_C.H0 R11, R8, R9, R10",
        "F2FP.F16.E3M4.UNPACK_B.H0 R11, R9",
        "F2FP.BF16.E4M3.UNPACK_B.H0.B0 R11, R9, R10",
        "F2FP.SATNARROW.S2_6.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.SATFINITE.S2_6.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.BF16.S2_6.UNPACK_B.H0.B0 R11, R9, R10",
        "HMNMX2.IS_A R11, P0, P1, R8, R9, PT",
    ]),
    ([
        (0x3f800000, 0x3f803838, 0x7f7f7f7f),
        (0x3f800000, 0x3f803838, 0x7f7f3f80),
        (0x3f800000, 0x3f803838, 0x3f807f7f),
        (0x3f800000, 0x3f803838, 0x80817e7d),
        (0x3f800000, 0x3f803838, 0x7d7e8180),
        (0x3f800000, 0x3f803838, 0x007f0000),
        (0x3f800000, 0x3f803838, 0x007f8000),
        (0x3f800000, 0x3f803838, 0x7f000000),
        (0x3f800000, 0x3f803838, 0x00000000),
        (0x3f800000, 0x3f803838, 0x3f803f80),
        (0x3f800000, 0x3f803838, 0x40004000),
        (0x3f800000, 0x3f803838, 0x0000807f),
        (0x7f800000, 0xff800000, 0x7f7f7f7f),
        (0x7fc00000, 0xffc00000, 0x7f7f7f7f),
        (0x7e007e00, 0x3c007e00, 0x7f7f7f7f),
        (0x80000000, 0x00008000, 0x00008000),
        (0x80008000, 0x00000000, 0x80000000),
        (0x3c003c00, 0x3c003c00, 0xc000c000),
        (0x7c007e00, 0x00010001, 0x3c003c00),
        (0x7f7fffff, 0xff7fffff, 0x7f7f7f7f),
        (0x00400000, 0x00400001, 0x7f7f7f7f),
        (0x80000001, 0x80000000, 0x7f7f7f7f),
        (0xc4000000, 0x44000000, 0x7f7f7f7f),
        (0xbf800000, 0x3fc00000, 0x7f7f7f7f),
    ], [
        "F2FP.SATNARROW.S2_6.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.SATFINITE.S2_6.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.SATFINITE.S2_6.BF16.UNPACK_B_MERGE_C R11, R9, R10",
        "F2FP.BF16.E4M3.UNPACK_B.H0.H0 R11, R9, R10",
        "F2FP.BF16.E4M3.UNPACK_B.H0.H1 R11, R9, R10",
        "F2FP.BF16.E4M3.UNPACK_B.H0.B0 R11, R9, R10",
        "F2FP.BF16.E4M3.UNPACK_B.H0.B3 R11, R9, R10",
        "F2FP.BF16.E2M1.UNPACK_B.B0.B1 R11, R9, R10",
        "F2FP.BF16.E2M1.UNPACK_B.B0.H0 R11, R9, R10",
        "F2FP.SATFINITE.BF16.F32.PACK_AB R11, R8, R9",
        "F2FP.SATFINITE.F16.F32.PACK_AB R11, R8, R9",
        "F2FP.RELU.F16.F32.PACK_AB R11, R8, R9",
        "F2FP.E4M3.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.E5M2.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2FP.E8.F32.PACK_AB_MERGE_C.RP R11, R8, R9, R10",
        "F2FP.SATFINITE.E8.F32.PACK_AB_MERGE_C.RP R11, R8, R9, R10",
        "F2FP.RELU.SATFINITE.E4M3.F32.PACK_AB_MERGE_C R11, R8, R9, R10",
        "F2IP.S8.F32.RELU.ROUND.H0 R11, R8, R9, R10",
        "HMNMX2.IS_A R11, P0, P1, R8, R9, PT",
        "HMNMX2.IS_A R11, P0, P1, R8, R9, !PT",
        "HFMA2.RELU R11, R8, R9, R10, !PT",
        "HFMA2.FMZ R11, R8, R9, R10",
        "HFMA2.OOB R11, R8, R9, R10",
        "HMUL2.FMZ R11, R8, R9",
        "HSET2.BF16_V2.LT.AND.BF R11, R8, R9, PT",
    ]),
]


def read_predicate(inst: str) -> bool:
    return inst.startswith(("HSETP2.", "HMNMX2.IS_A"))


def kernel(ops: list[str]) -> bytes:
    lines = [
        "#fn t(a<4>, b<4>, c<4>, out<8>) {",
        "#pragma MAXREG_COUNT(32)",
        "LDCU.64 {UR4, UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]",
        "LDC.64 {R6, R7}, #param(out);[1:7:{}:1:0]",
        "LDC R8, #param(a);[2:7:{}:1:0]",
        "LDC R9, #param(b);[3:7:{}:1:0]",
        "LDC R10, #param(c);[4:7:{}:1:0]",
        "NOP;[7:7:{0,1,2,3,4}:8:1]",
    ]
    for i, inst in enumerate(ops):
        lines.append(inst + ";[7:7:{5}:12:1]")
        if read_predicate(inst):
            lines += [
                "SEL R11, RZ, 1, !P0;[7:7:{}:8:1]",
                "@P1 IADD3 R11, R11, 2, RZ;[7:7:{}:8:1]",
            ]
        lines.append(f"STG.E desc[{{UR4,UR5}}][{{R6,R7}}+0x{4 * i:x}], R11;[7:5:{{}}:8:1]")
    lines += ["EXIT;[7:7:{5}:5:0]", "}"]
    return assemble("\n".join(lines))


def measure() -> list[list[tuple[int, ...]]]:
    matrices = []
    for cases, ops in BATCHES:
        mod = CudaModule(kernel(ops))
        out = mod.devmem_alloc(256)
        try:
            rows = []
            for a, b, c in cases:
                mod.launch("t", grid=(1,), block=(1,), args=[a, b, c, out])
                mod.synchronize()
                rows.append(struct.unpack(f"<{len(ops)}I", mod.device_read(out, 4 * len(ops))))
            matrices.append(list(zip(*rows)))
        finally:
            mod.devmem_free(out)
    return matrices


def render(matrices: list[list[tuple[int, ...]]]) -> str:
    lines = ["// SM120 hardware readbacks generated by probe_packed.py. Do not edit."]
    for n, ((cases, ops), results) in enumerate(zip(BATCHES, matrices, strict=True)):
        lines += ["", f"constexpr Input sample{n}[] = {{"]
        for a, b, c in cases:
            lines.append(f"    {{0x{a:08x}, 0x{b:08x}, 0x{c:08x}}},")
        lines.append("};")
        for inst, row in zip(ops, results, strict=True):
            assert len(row) == len(cases)
            lo, hi = assemble_flat(inst + ";[7:7:{5}:12:1]")[0]
            pred = "true" if read_predicate(inst) else "false"
            lines += [f"// {inst}", f"check(sample{n}, {{0x{lo:016x}, 0x{hi:016x}}}, {pred}, {{"]
            for j in range(0, len(row), 8):
                lines.append("    " + ", ".join(f"0x{x:08x}" for x in row[j:j + 8]) + ",")
            lines.append("});")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="assemble kernels without using CUDA")
    group.add_argument("--update", action="store_true", help="replace the checked-in CPU fixture")
    args = parser.parse_args()
    count = sum(len(cases) * len(ops) for cases, ops in BATCHES)
    if args.dry_run:
        for _, ops in BATCHES:
            kernel(ops)
        print(f"assembled {len(BATCHES)} kernels for {count} results")
        return 0
    actual = render(measure())
    if args.update:
        ORACLE.write_text(actual)
    elif actual != ORACLE.read_text():
        print(f"SM120 results differ from {ORACLE.name}", file=sys.stderr)
        return 1
    print(f"{count} SM120 results verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
