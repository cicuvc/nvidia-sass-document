"""sm_120 ordered STS/LDS -> cp.async -> wait_all -> LDS. Check every word."""

from pathlib import Path
import sys
import csv
import argparse
import itertools
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from assembler import CudaModule, assemble  # noqa: E402


def group(r, n):
    if n == 1:
        return f"R{r}"
    return "{" + ",".join(f"R{x}" for x in range(r, r + n)) + "}"


def pad(mode, slots):
    ops = {
        "D": "@!PT LDS RZ, [RZ]",
        "N": "NOP",
        "H": "SHFL.BFLY PT, R90, RZ, 0x1, 0x1f",
    }
    if mode == "omit":
        return []
    if mode == "wait":
        return ["NOP;[7:7:{1}:1:0]"] + pad("N", slots - 1)
    if mode == "delay":
        return ["NOP;[7:7:{}:13:1]"] * slots
    ops.update(
        X="@!PT LDG.E.STRONG.GPU R90, [{R10,R11}]",
        Y="@!PT STG.E.STRONG.GPU [{R12,R13}], R4",
        Z="@!PT STS [R17+0x4800], R4",
        A="LDS R90, [RZ+0x4800]",
        P="@!P0 LDS RZ, [RZ]",
    )
    seq = mode * slots if len(mode) == 1 else mode
    assert len(seq) == slots
    return [
        ops[c].replace("R90", f"R{90 + i}") + ";[7:7:{}:1:0]" for i, c in enumerate(seq)
    ]


def source(
    hazard="war",
    width="32",
    stride=128,
    pressure=0,
    mask=0xFFFFFFFF,
    mode="D",
    block=128,
    warm=True,
):
    words = int(width.split(".")[-1]) // 32
    suffix = "" if words == 1 else f".{32 * words}"
    assert stride >= 4 * words and block * stride <= 16384
    desc = "desc[{UR4,UR5}][{R10,R11}]"
    lines = [
        "#fn ordered(out<8>, data<8>) {",
        "#pragma MAXREG_COUNT(112)",
        "#pragma SHARED(0x6000)",
        "LDC.64 {R2,R3}, #param(out);[0:7:{}:1:0]",
        "LDC.64 {R6,R7}, #param(data);[1:7:{}:1:0]",
        "LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[2:7:{}:1:0]",
        "S2R R4, SR_TID.X;[3:7:{}:1:1]",
        "S2R R5, SR_CTAID.X;[4:7:{}:1:1]",
        f"IMAD.U32 R8, R5, 0x{block:x}, R4;[7:7:{{3,4}}:5:1]",
        "IMAD.WIDE.U32 {R12,R13}, R8, 0x30, {R2,R3};[7:7:{0}:5:1]",
        "IMAD.WIDE.U32 {R10,R11}, R4, 0x10, {R6,R7};[7:7:{1}:5:1]",
        "LOP3.LUT R15, R4, 0x1f, RZ, 0xc0;[7:7:{}:5:1]",
        f"IMAD.U32 R16, R4, 0x{stride:x}, RZ;[7:7:{{}}:5:1]",
        "SHF.L.U32 R17, R15, 0x7, RZ;[7:7:{}:5:1]",
        "MOV32I R18, 0x1;[7:7:{}:5:1]",
        "SHF.L.U32 R18, R18, R15, RZ;[7:7:{}:5:1]",
        f"LOP3.LUT R19, R18, 0x{mask:x}, RZ, 0xc0;[7:7:{{}}:5:1]",
        "ISETP.NE.AND P0, PT, R19, RZ, PT;[7:7:{}:13:1]",
    ]
    for i in range(4):
        lines.append(
            f"IADD3 R{24 + i}, R8, 0x{0x11000000 + i * 0x1000000:x}, RZ;[7:7:{{}}:5:1]"
        )
    if warm:
        lines.extend(
            [
                f"LDG.E.128.STRONG.GPU {{R32,R33,R34,R35}}, {desc};[5:7:{{2}}:1:1]",
                "MOV RZ, R32;[7:7:{5}:5:1]",
            ]
        )
    # Disjoint pressure region, initialized by warp 0.
    lines += [
        "ISETP.LT.AND P1, PT, R4, 0x20, PT;[7:7:{}:13:1]",
        "@P1 STS [R17+0x4800], R4;[7:7:{}:1:1]",
        "BAR.SYNC 0;[7:7:{2}:5:1]",
    ]
    if hazard == "read":
        lines += [
            f"STS{suffix} [R16+0x400], {group(24, words)};[7:7:{{}}:1:1]",
            "BAR.SYNC 0;[7:7:{}:5:1]",
        ]
    for i in range(pressure):
        lines.append(f"LDS R{52 + i}, [R17+0x4800];[7:7:{{}}:1:1]")
    if hazard != "read":
        lines.append(f"STS{suffix} [R16+0x400], {group(24, words)};[7:7:{{}}:1:1]")
    if hazard in ("war", "read"):
        lines.append(f"LDS{suffix} {group(40, words)}, [R16+0x400];[1:7:{{}}:1:1]")
    if hazard == "fence":
        lines += pad(mode, 4) + ["MEMBAR.ALL.CTA;[7:7:{}:6:1]"]
    else:
        lines += pad(mode, 3)
    guard = "" if mask == 0xFFFFFFFF else "@P0 "
    lines += [
        f"{guard}LDGSTS.E.{width} [R16+0x400], {desc};[7:2:{{}}:1:1]",
        "LDGDEPBAR;[0:7:{}:1:0]",
        "DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]",
        f"LDS{suffix} {group(44, words)}, [R16+0x400];[3:7:{{}}:1:1]",
        "BAR.SYNC 0;[7:7:{}:5:1]",
        f"LDS{suffix} {group(48, words)}, [R16+0x400];[4:7:{{}}:1:1]",
    ]
    for j, r in enumerate((40 if hazard in ("war", "read") else 24, 44, 48)):
        lines.append(
            f"STG.E{suffix}.STRONG.GPU [{{R12,R13}}+0x{16 * j:x}], {group(r, words)};[7:7:{{1,2,3,4}}:5:1]"
        )
    return "\n".join(lines + ["EXIT;[7:7:{}:5:0]", "}"])


def verify(mod, out, data, src, params, grid, reps):
    hazard, width, stride, pressure, mask, mode, block, warm = params
    n = block * grid
    w = int(width.split(".")[-1]) // 32
    idx = np.arange(n, dtype=np.uint32)
    old = idx[:, None] + (np.arange(w, dtype=np.uint32)[None, :] + 17) * 0x1000000
    active = ((mask >> (idx % 32)) & 1).astype(bool)
    expected = np.empty((n, 3, w), dtype=np.uint32)
    expected[:, 0] = old
    expected[:, 1:] = np.where(active[:, None], src[idx % block, :w], old)[:, None, :]
    all_bad = np.zeros(6, dtype=np.int64)
    sample = ["", "", ""]
    for rep in range(reps):
        mod.devmem_set(out, 0xBAD0BAD0, 12 * n)
        mod.launch("ordered", grid=(grid,), block=(block,), args=[out, data])
        mod.synchronize()
        actual = np.frombuffer(mod.device_read(out, n * 48), dtype=np.uint32).reshape(
            n, 3, 4
        )[:, :, :w]
        unequal = np.any(actual != expected, axis=2)
        bad = np.any(unequal, axis=1)
        if bad.any():
            # Check exact reversal for each enabled word, including partial vectors.
            other = np.where(active[:, None], src[idx % block, :w], old)
            reversed_values = np.stack([other, old, old], axis=1)
            strange = np.any(
                (actual != expected) & (actual != reversed_values), axis=(1, 2)
            )
            all_bad += [
                bad.sum(),
                *unequal.sum(axis=0),
                np.any(actual[:, 1] != actual[:, 2], axis=1).sum(),
                strange.sum(),
            ]
            if sample[0] == "":
                i = int(np.argmax(bad))
                sample = [
                    f"{rep}/{i}",
                    actual[i].tobytes().hex(),
                    expected[i].tobytes().hex(),
                ]
    return [reps, *all_bad, *sample]


def run(configs, grid, reps, path):
    first = CudaModule(assemble(source(), arch="sm120", strict_deps=True))
    print(first.device_name, flush=True)
    assert "5090" in first.device_name
    out = first.devmem_alloc(128 * 48 * grid)
    data = first.devmem_alloc(2048)
    src = np.arange(512, dtype=np.uint32).reshape(128, 4) + 0xA5000000
    first.device_write(data, src.tobytes())
    try:
        with path.open("w") as f:
            write = csv.writer(f, lineterminator="\n")
            write.writerow(
                [
                    "hazard",
                    "width",
                    "stride",
                    "pressure",
                    "mask",
                    "mode",
                    "block",
                    "warm",
                    "grid",
                    "reps",
                    "bad",
                    "old_bad",
                    "immediate_bad",
                    "post_bar_bad",
                    "changed",
                    "unexpected_word",
                    "rep/thread",
                    "actual",
                    "expected",
                ]
            )
            for cfg in configs:
                code = source(*cfg)
                mod = CudaModule(assemble(code, arch="sm120", strict_deps=True))
                res = verify(mod, out, data, src, cfg, grid, reps)
                write.writerow([*cfg, grid, *res])
                f.flush()

    finally:
        first.devmem_free(out)
        first.devmem_free(data)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--grid", type=int, default=512)
    p.add_argument("--reps", type=int, default=4)
    p.add_argument("--output", type=Path)
    p.add_argument("--spacing", action="store_true")
    ns = p.parse_args()
    if ns.spacing:
        configs = itertools.product(
            ("waw", "read", "war"),
            ("32", "128"),
            (16, 128),
            (16,),
            (0xFFFFFFFF,),
            (
                "DDD",
                "DDN",
                "DND",
                "NDD",
                "DNN",
                "NDN",
                "NND",
                "NNN",
                "delay",
                "HHH",
                "X",
                "Y",
                "Z",
                "A",
                "P",
                "wait",
            ),
            (128,),
            (True,),
        )
        configs = (cfg for cfg in configs if cfg[5] != "wait" or cfg[0] != "waw")
        name = "spacing.csv"
    else:
        configs = itertools.product(
            ("waw", "war", "read", "fence"),
            ("32", "64", "128", "BYPASS.128"),
            (16, 128),
            (0, 16),
            (0xFFFFFFFF, 0xAAAAAAAA, 0x80000000),
            ("D", "N", "omit"),
            (128,),
            (True,),
        )
        name = "correctness.csv"
    run(configs, ns.grid, ns.reps, ns.output or HERE / name)
