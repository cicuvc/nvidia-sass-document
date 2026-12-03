#!/usr/bin/env python3
"""GB202 IADD3 -> IADD3, with a launch-time switch for concurrent write traffic."""
import argparse
import collections
import gzip
import json
import struct
import tempfile
from pathlib import Path

from probe_fixed_raw_mio_return import checked_module, load_image, native_template


def program(gap, slot, bank, layout, count):
    rd = 40 + bank
    last_ffma = 60 + 2*((count-1) % 14) + bank
    # Consumer reads two independent constants equal to 4 and 8.
    p = bank if layout == "same" else 1-bank
    a, b = 24+p, 26+p
    operands = [a, b]
    operands.insert(slot, rd)
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "LDC R13, c[0x0][0x388];[3:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{1,2}:8:0]",
        "ISETP.NE.AND P0, PT, R13, RZ, PT;[7:7:{3}:13:1]",
        "LDG.E R12, desc[{UR4,UR5}][{R2,R3}+0x400];[4:7:{0}:5:1]",
        "NOP;[7:7:{4}:8:0]",
    ]
    for r, v in ((16, 9), (17, 15), (18, 7), (24, 4), (25, 4), (26, 8), (27, 8),
                 (30, 0x3f000000), (31, 0x40000000), (32, 0x3f800000),
                 (rd, 100), (54+bank, 0), (last_ffma, 0)):
        lines.append(f"MOV32I R{r}, {v:#x};[7:7:{{}}:8:1]")
    lines += [
        "CS2R {R10,R11}, SR_CLOCKLO;[7:7:{}:5:0]",
        f"@P0 LDG.E R{54+bank}, desc[{{UR4,UR5}}][{{R2,R3}}+0x400];[4:7:{{}}:1:1]",
    ]
    for i in range(count):
        lines.append(f"@P0 FFMA R{60 + 2*(i%14) + bank}, R30, R31, R32;[7:7:{{}}:1:0:7]")
    lines += [
        f"IADD3 R{rd}, R16, R17, R18;[7:7:{{}}:{gap}:0]",
        "IADD3 R44, " + ", ".join(f"R{r}" for r in operands) + ";[7:7:{}:1:0]",
        "CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:5:0]",
        "NOP;[7:7:{4}:8:0]",
    ]
    lines += ["NOP;[7:7:{}:8:0]"] * 12
    for i, reg in enumerate((10, 20, rd, 44, 54+bank, last_ffma)):
        lines.append(f"STG.E desc[{{UR4,UR5}}][{{R8,R9}}+{4*i}], R{reg};[7:7:{{}}:8:0]")
    return lines


def run(mod, reps):
    seed = 0x12345678
    buf = mod.devmem_alloc(1028)
    hist = collections.Counter()
    try:
        mod.device_write(buf + 1024, struct.pack("<I", seed))
        for rep in range(reps + 1):
            for active in (rep % 2, 1 - rep % 2):
                mod.device_write(buf, b'\xa5' * 1024)
                mod.launch("rfprobe", grid=(1,), block=(32,), args=[buf, active])
                mod.synchronize()
                data = mod.device_read(buf, 1024)
                rows = {struct.unpack_from("<6I", data, 32*lane) for lane in range(32)}
                if len(rows) != 1:
                    raise ValueError(rows)
                start, end, result, sample, load, last = rows.pop()
                if result != 31 or load != (seed if active else 0) or last != (0x40000000 if active else 0):
                    raise ValueError((result, load, last, active))
                if rep:
                    hist[active, sample, (end-start) % 2**32] += 1
    finally:
        mod.devmem_free(buf)
    return [list(k)+[n] for k, n in sorted(hist.items())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reps", type=int, default=50)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.reps < 1:
        parser.error("reps must be positive")
    with tempfile.TemporaryDirectory() as temp:
        shell = native_template(Path(temp), "/usr/local/cuda-13.4/bin/ptxas")
    cases = []
    for count in (26, 29, 32, 35):
        for gap in range(2, 7):
            for slot in range(3):
                for bank in (0, 1):
                    for layout in ("same", "opposite"):
                        lines = program(gap, slot, bank, layout, count)
                        hist = run(checked_module(load_image(shell, lines)), args.reps)
                        cases.append(dict(count=count, gap=gap, slot=slot, bank=bank,
                                          layout=layout, hist=hist))
    data = dict(gpu="RTX 5090", columns=["traffic_on", "consumer_word", "clock_span", "launches"],
                cases=cases)
    args.output.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
