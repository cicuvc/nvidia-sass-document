#!/usr/bin/env python3
"""Time IMAD burst -> overwrite with the same register or a same-bank control."""
import argparse
import collections
import gzip
import json
from pathlib import Path
import struct
import tempfile

from probe_fixed_raw_mio_return import checked_module, load_image, native_template
from probe_scalar_admission_depth import BARRIER_PLACEMENTS

NEW = 0x3f800001
N = 6


def registers(i):
    return 16 + 4*i, 17 + 4*i, 18 + 4*i, 56 + 2*i


def program(place, prefix, shape, age, slot, writer, alias, writer_stall):
    actors, _ = BARRIER_PLACEMENTS[place]
    target = registers(age)[slot]
    control = 74 + target % 2
    dest = target if alias else control
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "SHR R5, R4, 0x5;[7:7:{2}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x40, {R2,R3};[7:7:{1}:8:0]",
        "ISETP.EQ.AND P0, PT, R5, RZ, PT;[7:7:{}:13:1]",
        f"ISETP.EQ.OR P0, PT, R5, {actors[1]}, P0;[7:7:{{}}:13:1]",
    ]
    for i in range(N):
        for reg, value in zip(registers(i), (3, 5, 7, 0)):
            lines.append(f"MOV32I R{reg}, {value};[7:7:{{}}:6:1]")
    lines += [
        f"MOV32I R52, {NEW:#x};[7:7:{{}}:6:1]",
        f"MOV32I R{control}, 0;[7:7:{{}}:6:1]",
        "BAR.SYNC 0;[7:7:{0}:5:1]",
        "@!P0 BRA #label(done);[7:7:{}:5:1]",
        "BAR.SYNC 1, 0x40;[7:7:{}:5:1]",
        "CS2R {R10,R11}, SR_CLOCKLO;[7:7:{}:5:0]",
    ]
    lines += ["IMAD.HI RZ, PT, RZ, RZ, RZ;[7:7:{}:1:0]"] * prefix
    for i in range(N):
        a, b, c, d = registers(i)
        srcs = f"R{a}, R{b}, R{c}" if shape == "three" else f"R{a}, 3, RZ"
        lines.append(f"IMAD R{d}, {srcs};[7:7:{{}}:1:0]")
    if writer == "mov32i":
        lines.append(f"MOV32I R{dest}, {NEW:#x};[7:7:{{}}:{writer_stall}:0]")
    else:
        lines.append(f"FADD R{dest}, R52, RZ;[7:7:{{}}:{writer_stall}:0]")
    lines.append("CS2R {R12,R13}, SR_CLOCKLO;[7:7:{}:8:0]")
    lines += ["NOP;[7:7:{}:8:0]"] * 16
    # All readbacks have identical encodings between alias and control.
    outputs = [10, 12, target, control, *(registers(i)[3] for i in range(N))]
    for i, r in enumerate(outputs):
        lines.append(f"STG.E desc[{{UR4,UR5}}][{{R8,R9}}+{i*4}], R{r};[7:7:{{}}:8:0]")
    return lines + ["#def_label(done)"]


def run(mod, place, reps):
    actors, _ = BARRIER_PLACEMENTS[place]
    threads = (1 + max(actors)) * 32
    size = threads * 64
    buf = mod.devmem_alloc(size)
    hist = collections.Counter()
    try:
        for rep in range(reps + 1):
            mod.device_write(buf, b'\xa5' * size)
            mod.launch("rfprobe", grid=(1,), block=(threads,), args=[buf, 0])
            mod.synchronize()
            data = mod.device_read(buf, size)
            spans, payloads = [], []
            for warp in actors:
                rows = {struct.unpack_from("<10I", data, 64*(32*warp+l)) for l in range(32)}
                if len(rows) != 1:
                    raise ValueError(("lane mismatch", rows))
                start, end, *values = rows.pop()
                spans.append((end-start) % 2**32)
                payloads.append(tuple(values))
            if rep:
                hist[(*spans, *payloads)] += 1
    finally:
        mod.devmem_free(buf)
    return hist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reps", type=int, default=80)
    parser.add_argument("--writer-stall", type=int, choices=(1, 2), default=1,
                        help="post-writer spacing to the ending clock (timing control)")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.reps < 1:
        parser.error("reps must be positive")
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas", barrier_id=1)
    cases = []
    for place in ("same2", "diff2"):
        for prefix in (0, 16):
            for shape in ("one", "three"):
                slots = (0, 3) if shape == "one" else range(4)
                answer = 9 if shape == "one" else 22
                for age in (0, 4, 5):
                    for slot in slots:
                        for writer in ("mov32i", "fadd"):
                            pair = [load_image(shell, program(place, prefix, shape, age, slot, writer, alias, args.writer_stall))
                                    for alias in (False, True)]
                            if sum(a != b for a, b in zip(*pair)) != 1:
                                raise AssertionError("alias control must change exactly one destination byte")
                            for alias, cubin in enumerate(pair):
                                hist = run(checked_module(cubin), place, args.reps)
                                for _, _, *payloads in hist:
                                    for target, control, *results in payloads:
                                        expected = [answer]*N
                                        if alias and slot == 3:
                                            expected[age] = NEW
                                        old_target = (3, 5, 7, answer)[slot]
                                        if (target, control, results) != (
                                                NEW if alias else old_target,
                                                0 if alias else NEW, expected):
                                            raise ValueError((shape, age, slot, alias, target, control, results))
                                cases.append(dict(place=place, prefix=prefix, shape=shape, age=age,
                                                  slot=slot, writer=writer, alias=alias,
                                                  hist=[[*k, n] for k, n in sorted(hist.items())]))
    args.output.write_bytes(gzip.compress(json.dumps(dict(
        gpu="RTX 5090", writer_stall=args.writer_stall, columns=["span_w0","span_other","values_w0","values_other","launches"],
        cases=cases), separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
