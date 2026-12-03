#!/usr/bin/env python3
"""Observe IMAD sources and results at the tail of a two-warp Heavy burst."""
import argparse
import collections
import gzip
import json
from itertools import product
import struct
import tempfile
from pathlib import Path

from probe_fixed_raw_mio_return import checked_module, load_image, native_template
from probe_scalar_admission_depth import BARRIER_PLACEMENTS

SOURCES = (24, 26, 28)  # three distinct rows of the same bank
VALUES = (3, 5, 7)
REPLACEMENT = 0x3f800001  # a normal FP32 number, exactly copied by FADD(x, +0)
POISON = 0xdeadbeef
PREFIX = {"lo": "IMAD RZ, RZ, RZ, RZ", "hi": "IMAD.HI RZ, PT, RZ, RZ, RZ"}


def result(values):
    a, b, c = values
    return (a * b + c) & 0xffffffff


def program(place, form, count, slot, writer, mode, read_gap, trailing_prefix):
    _, observer = BARRIER_PLACEMENTS[place]
    comparison = "EQ" if place == "same2" else "LT"
    limit = 0 if place == "same2" else 2
    role = "R6" if place == "same2" else "R5"
    src = SOURCES[slot]
    dst = src if mode in ("alias", "return") else 48
    initial = dict(zip(SOURCES, VALUES))
    if mode == "preload":
        initial[src] = REPLACEMENT
    initial.update({40: POISON, 48: VALUES[slot], 52: REPLACEMENT})
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "SHR R5, R4, 0x5;[7:7:{2}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{1}:8:0]",
        "LOP3.LUT R6, R5, 0x3, RZ, 0xc0;[7:7:{}:5:1]",
        f"ISETP.{comparison}.AND P0, PT, {role}, {limit}, PT;[7:7:{{}}:13:1]",
        f"ISETP.EQ.AND P1, PT, R5, {observer}, PT;[7:7:{{}}:13:1]",
    ]
    lines += [f"MOV32I R{r}, {v:#x};[7:7:{{}}:8:1]" for r, v in initial.items()]
    lines += [
        "BAR.SYNC 0;[7:7:{0}:5:1]",
        "@P0 BRA #label(start);[7:7:{}:5:1]",
        "@!P1 BRA #label(done);[7:7:{}:5:1]",
        "#def_label(start)",
        "BAR.SYNC 1, 0x60;[7:7:{}:5:1]",
        "@P1 BRA #label(observer);[7:7:{}:5:1]",
    ]
    prefix_op = PREFIX[form] + ";[7:7:{}:1:0]"
    lines += [prefix_op] * (count - trailing_prefix)
    if mode == "return":
        # An older, already launched SHFL changes the source independently
        # of any younger scalar overwrite. Only the final stores wait for it.
        first = min(read_gap, 7)
        lines.append(f"SHFL.IDX PT, R{src}, R52, RZ, 0x1f;[5:7:{{}}:{first}:0]")
        remaining = read_gap - first
        while remaining:
            step = min(remaining, 7)
            lines.append(f"NOP;[7:7:{{}}:{step}:0]")
            remaining -= step
        lines += [prefix_op] * trailing_prefix
        lines += [
            f"IADD3 R42, R{src}, RZ, RZ;[7:7:{{}}:1:0]",
            f"{writer.upper()} R40, R24, R26, R28;[7:7:{{}}:1:0]",
            f"IADD3 R43, R{src}, RZ, RZ;[7:7:{{}}:5:0]",
        ]
    else:
        overwrite = (f"MOV32I R{dst}, {REPLACEMENT:#x}" if writer == "mov32i"
                     else f"FADD R{dst}, R52, RZ")
        lines += [
            "IMAD R40, R24, R26, R28;[7:7:{}:1:0]",
            overwrite + f";[7:7:{{}}:{read_gap}:0]",
            f"IADD3 R42, R{dst}, RZ, RZ;[7:7:{{}}:1:0]",
            "IADD3 R43, R40, RZ, RZ;[7:7:{}:5:0]",
        ]
    lines += [
        "BRA #label(join);[7:7:{}:5:1]",
        "#def_label(observer)",
        "CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:5:0]",
        "#def_label(join)",
        "BAR.SYNC 2, 0x60;[7:7:{}:5:1]",
        "@!P1 BRA #label(store);[7:7:{}:5:1]",
        "CS2R {R22,R23}, SR_CLOCKLO;[7:7:{}:8:0]",
        "STG.E desc[{UR4,UR5}][{R8,R9}+24], R20;[7:7:{}:8:0]",
        "STG.E desc[{UR4,UR5}][{R8,R9}+28], R22;[7:7:{}:8:0]",
        "BRA #label(done);[7:7:{}:5:1]",
        "#def_label(store)",
    ]
    if mode == "return":
        lines.append("NOP;[7:7:{5}:8:0]")
    lines += ["NOP;[7:7:{}:8:0]"] * 20
    for i, r in enumerate((42, 43, 40, src, dst)):
        lines.append(f"STG.E desc[{{UR4,UR5}}][{{R8,R9}}+{4*i}], R{r};[7:7:{{}}:8:0]")
    lines.append("#def_label(done)")
    return lines


def run(template, place, form, count, slot, writer, mode, read_gap, reps, trailing_prefix):
    actors, observer = BARRIER_PLACEMENTS[place]
    threads = 32 * (1 + max(*actors, observer))
    lines = program(place, form, count, slot, writer, mode, read_gap, trailing_prefix)
    mod = checked_module(load_image(template, lines))
    size = threads * 32
    buf = mod.devmem_alloc(size)
    hist = collections.Counter()
    changed = list(VALUES)
    changed[slot] = REPLACEMENT
    expected = sum if writer == "iadd3" else result
    valid = {expected(VALUES), expected(changed)}
    try:
        for rep in range(reps + 1):
            mod.device_write(buf, b'\xa5' * size)
            mod.launch("rfprobe", grid=(1,), block=(threads,), args=[buf, 0])
            mod.synchronize()
            data = mod.device_read(buf, size)
            clocks = {struct.unpack_from("<II", data, observer*1024 + lane*32 + 24) for lane in range(32)}
            if len(clocks) != 1:
                raise ValueError(clocks)
            start, end = clocks.pop()
            for warp in actors:
                rows = {struct.unpack_from("<5I", data, warp*1024 + lane*32) for lane in range(32)}
                if len(rows) != 1:
                    raise ValueError(rows)
                early_dst, early_result, settled, final_src, final_dst = rows.pop()
                expected_src = VALUES[slot] if mode == "distinct" else REPLACEMENT
                if final_src != expected_src or final_dst != REPLACEMENT or settled not in valid:
                    raise ValueError((settled, final_src, final_dst))
                if mode in ("distinct", "preload") and settled != expected(changed if mode == "preload" else VALUES):
                    raise ValueError((mode, settled))
                if mode == "return" and not {early_dst, early_result} <= {VALUES[slot], REPLACEMENT}:
                    raise ValueError(("return snapshots", early_dst, early_result))
                if rep:
                    hist[(warp, early_dst, early_result, settled, (end-start) % 2**32)] += 1
    finally:
        mod.devmem_free(buf)
    return [list(key) + [n] for key, n in sorted(hist.items())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counts", nargs="+", type=int, default=[0, 6, 10, 12, 14, 18, 24])
    parser.add_argument("--return-scan", action="store_true")
    parser.add_argument("--trailing-prefix", type=int, default=0,
                        help="place this many prefix operations after SHFL in a return scan")
    parser.add_argument("--reps", type=int, default=50)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.reps < 1 or min(args.counts) < 0:
        parser.error("need positive reps and nonnegative counts")
    if not 0 <= args.trailing_prefix <= min(args.counts) or (args.trailing_prefix and not args.return_scan):
        parser.error("a trailing prefix requires a return scan with enough prefix operations")
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas", barrier_id=2)
    cases = []
    if args.return_scan:
        writers, modes = ("imad", "iadd3"), ("return",)
        gaps = (1, 4, 8, 12, 16, 18, 20, 22, 24, 26, 28, 32)
        fields = ["before_source", "after_source", "reader_result"]
    else:
        writers, modes, gaps = ("mov32i", "fadd"), ("alias", "distinct", "preload"), (1, 4)
        fields = ["early_writer", "early_imad", "final_imad"]
    for place, n in product(("same2", "diff2"), args.counts):
        forms = ("lo", "hi") if n else ("lo",)
        for form, slot, op, mode, gap in product(forms, range(3), writers, modes, gaps):
            hist = run(shell, place, form, n, slot, op, mode, gap, args.reps, args.trailing_prefix)
            cases.append(dict(place=place, prefix=form, count=n, slot=slot, writer=op,
                              mode=mode, read_gap=gap, hist=hist))
    data = dict(gpu="RTX 5090", hist_columns=["warp", *fields, "observer_span", "warp_samples"],
                trailing_prefix=args.trailing_prefix, cases=cases)
    args.output.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
