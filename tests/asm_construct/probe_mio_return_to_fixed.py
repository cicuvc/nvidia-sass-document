#!/usr/bin/env python3
"""Observe a pending sm120 GPR result with a scalar reader under bank pressure."""

import argparse
import collections
import csv
import json
import statistics
import struct
import sys
import tempfile
from pathlib import Path

from probe_fixed_raw_mio_return import checked_module, load_image, native_template

# Fresh payloads, their reciprocals and sums with 1.0 are exact FP32.
# Neither payload occurs in the FFMA pressure stream (0.5 * 2 + 0.5).
PAYLOADS = (0x41000000, 0x41800000)  # 8, 16
RECIPROCALS = (0x3E000000, 0x3D800000)  # 1/8, 1/16
POISON = 0x40800000  # 4.0
PRODUCERS = {
    "ldg": "LDG.E R{rd}, desc[{{UR4,UR5}}][{{R2,R3}}+28]",
    "shfl": "SHFL.IDX PT, R{rd}, R27, RZ, 0x1f",
    "mufu": "MUFU.RCP R{rd}, R27",
}
READERS = {
    "fadd": ("FADD R35, R{rd}, 0f3f800000", (0x41100000, 0x41880000), 0x40A00000),
    "mufu": ("MUFU.RCP R35, R{rd}", RECIPROCALS, 0x3E800000),
    "iadd3": ("IADD3 R35, R{rd}, 1, RZ", tuple(x + 1 for x in PAYLOADS), POISON + 1),
}


def source(producer, reader, bank, pressure, count, gap, wait):
    rd = 54 + (bank == "O")
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[3:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[0:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{0,2}:8:0]",
        "LDG.E R12, desc[{UR4,UR5}][{R2,R3}+28];[4:7:{3}:5:1]",
        "LDC R27, c[0x0][0x388];[1:7:{4}:5:1]",
        "MOV32I R24, 0x3f000000;[7:7:{1}:5:1]",
        "MOV32I R25, 0x40000000;[7:7:{}:5:1]",
        "MOV32I R26, 0x3f000000;[7:7:{}:5:1]",
        f"MOV32I R{rd}, 0x40800000;[7:7:{{}}:8:0]",
        "CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:5:0]",
        PRODUCERS[producer].format(rd=rd) + ";[4:7:{}:1:1]",
    ]
    for i in range(count):
        dest = 60 + (pressure == "O") + 2 * (i % 14)
        stall = gap if i == count - 1 else 1
        lines.append(f"FFMA R{dest}, R24, R25, R26;[7:7:{{}}:{stall}:0:7]")
    req = "4" if wait else ""
    reader_wr = 5 if reader == "mufu" else 7
    reader_wait = "5" if reader == "mufu" else ""
    lines += [
        READERS[reader][0].format(rd=rd) + f";[{reader_wr}:7:{{{req}}}:1:0]",
        "CS2R {R22,R23}, SR_CLOCKLO;[7:7:{}:1:0]",
        "CS2R {R30,R31}, SR_CLOCKLO;[7:7:{4}:5:0]",
        "STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R8,R9}], {R20,R21};[7:7:{}:8:0]",
        "STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+8], {R22,R23};[7:7:{}:8:0]",
        "STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+16], {R30,R31};[7:7:{}:8:0]",
        f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+24], R35;[7:7:{{{reader_wait}}}:8:0]",
        f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+28], R{rd};[7:7:{{}}:8:0]",
    ]
    return lines


def measure(module, producer, reader, wait, reps):
    buf = module.devmem_alloc(1024)
    hist = collections.Counter()
    _, expected, stale = READERS[reader]
    try:
        for i in range(reps + 1):
            index = i % len(PAYLOADS)
            seed = PAYLOADS[index]
            fresh = expected[index]
            source_value = RECIPROCALS[index] if producer == "mufu" else seed
            module.device_write(buf, bytes(28) + struct.pack("<I", seed) + bytes(992))
            module.launch("rfprobe", grid=(1,), block=(32,), args=[buf, source_value])
            module.synchronize()
            rows = set(struct.iter_unpack("<QQQII", module.device_read(buf, 1024)))
            if len(rows) != 1:
                raise ValueError(f"lane observations differ: {rows}")
            start, sampled, waited, observed, settled = rows.pop()
            if (
                settled != seed
                or observed not in (fresh, stale)
                or (wait and observed != fresh)
            ):
                raise ValueError(
                    f"unexpected sampled/settled result: {observed:#x}/{settled:#x}"
                )
            if i:
                hist[
                    (
                        (sampled - start) & 0xFFFFFFFF,
                        (waited - start) & 0xFFFFFFFF,
                        observed == fresh,
                        seed,
                    )
                ] += 1
    finally:
        module.devmem_free(buf)
    return hist


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    ap.add_argument(
        "--producers", nargs="+", choices=PRODUCERS, default=list(PRODUCERS)
    )
    ap.add_argument("--readers", nargs="+", choices=READERS, default=["fadd", "iadd3"])
    ap.add_argument("--banks", nargs="+", choices=["E", "O"], default=["E", "O"])
    ap.add_argument("--counts", nargs="+", type=int, required=True)
    ap.add_argument("--gaps", nargs="+", type=int, default=[1])
    ap.add_argument("--wait", action="store_true")
    ap.add_argument("--reps", type=int, default=100)
    args = ap.parse_args()
    if (
        min(args.counts) < 1
        or args.reps < 1
        or any(g not in range(1, 8) for g in args.gaps)
    ):
        ap.error("positive counts/reps and gaps 1..7 required")
    with tempfile.TemporaryDirectory() as directory:
        shell = native_template(Path(directory), args.ptxas)
    writer = csv.writer(sys.stdout)
    writer.writerow(
        "producer reader bank pressure n gap req reps fresh sample end hist".split()
    )
    for p in args.producers:
        for reader in args.readers:
            for n in args.counts:
                for gap in args.gaps:
                    for bank in args.banks:
                        for pressure in ("E", "O"):
                            lines = source(p, reader, bank, pressure, n, gap, args.wait)
                            hist = measure(
                                checked_module(load_image(shell, lines)),
                                p,
                                reader,
                                args.wait,
                                args.reps,
                            )
                            med = [
                                statistics.median(k[i] for k in hist.elements())
                                for i in (0, 1)
                            ]
                            fresh = sum(n for (_, _, f, _), n in hist.items() if f)
                            writer.writerow(
                                [
                                    p,
                                    reader,
                                    bank,
                                    pressure,
                                    n,
                                    gap,
                                    int(args.wait),
                                    args.reps,
                                    fresh,
                                    *med,
                                    json.dumps(
                                        [
                                            list(k) + [v]
                                            for k, v in sorted(hist.items())
                                        ],
                                        separators=(",", ":"),
                                    ),
                                ]
                            )
                            sys.stdout.flush()


if __name__ == "__main__":
    main()
