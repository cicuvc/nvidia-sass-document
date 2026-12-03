#!/usr/bin/env python3
"""Repeat the GB202 Heavy admission sweep with real, lane-varying IMAD inputs."""
import argparse
import collections
import gzip
import json
import struct
import tempfile
from pathlib import Path

from probe_fixed_raw_mio_return import checked_module, load_image, native_template
from probe_scalar_admission_depth import BARRIER_PLACEMENTS, barrier_source

# Offsets from the first even register of a rotating row group. None means RZ.
LAYOUTS = {"rzout": (None, None, None), "zero": (None, None, None),
           "one": (None, None, 0), "eo": (0, 1, None), "ee": (0, 2, None),
           "eeo": (0, 1, 2), "eee": (0, 2, 4)}


def sources(layout, i):
    return [None if offset is None else 24 + (2*i + offset) % 36
            for offset in LAYOUTS[layout]]


def image(shell, layout, n, placement, delay, marked):
    # Keep the identification branches and the timing/barrier body of the
    # original depth experiment. Substitute just the producer burst.
    src, threads = barrier_source(0, "fmaheavy", placement, active=True)
    if delay is not None:
        actors, observer = BARRIER_PLACEMENTS[placement]
        ops = src.splitlines()
        start = next(i for i, op in enumerate(ops) if "BAR.SYNC 0;" in op)
        end = ops.index("#def_label(join)")
        roles = [
            "ISETP.EQ.AND P1, PT, R5, %d, PT;[7:7:{}:13:1]" % observer,
            "ISETP.EQ.AND P2, PT, R5, %d, PT;[7:7:{}:13:1]" % actors[1],
            "ISETP.EQ.AND P0, PT, R5, RZ, PT;[7:7:{}:13:1]",
            "ISETP.EQ.OR P0, PT, R5, %d, P0;[7:7:{}:13:1]" % actors[1],
            "BAR.SYNC 0;[7:7:{}:5:1]",
            "@P1 BRA #label(start);[7:7:{}:5:1]",
            "@!P0 BRA #label(done);[7:7:{}:5:1]",
            "#def_label(start)", "BAR.SYNC 2, 0x60;[7:7:{}:5:1]",
            "@P1 CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:5:0]",
            "@P1 BRA #label(join);[7:7:{}:5:1]",
            "@!P2 BRA #label(ready);[7:7:{}:5:1]",
            *(["NOP;[7:7:{}:8:0]"] * delay), "#def_label(ready)",
            "CS2R {R14,R15}, SR_CLOCKLO;[7:7:{}:5:0]",
            "#def_label(producer)", "BRA #label(join);[7:7:{}:5:1]",
        ]
        src = "\n".join(ops[:start] + roles + ops[end:])
    lines = []
    for raw in src.splitlines():
        line = raw.strip()
        if line.startswith(("#fn", "#pragma", "EXIT;")) or line == "}":
            continue
        if line.startswith("BAR.SYNC 0;"):
            lines.append("IMAD.WIDE.U32 {R10,R11}, R4, 0x80, {R2,R3};[7:7:{0}:8:0]")
            for r in range(24, 60):
                lines.append(f"IADD3 R{r}, R4, {r}, RZ;[7:7:{{}}:6:1]")
        if line == "#def_label(done)":
            lines += ["BRA #label(done);[7:7:{}:5:1]", "#def_label(save)"]
            lines += ["NOP;[7:7:{}:8:0]"] * 12
            if marked:
                lines.append("STG.E.STRONG.GPU [{R10,R11}+120], R14;[7:7:{}:8:0]")
            if layout != "rzout":
                for i in range(n):
                    lines.append(f"STG.E.STRONG.GPU [{{R10,R11}}+{16+4*i}], R{60+i};[7:7:{{}}:8:0]")
        line = line.replace("#param(out)", "c[0x0][0x380]")
        line = line.replace("@!P0 BRA #label(done)", "@!P0 BRA #label(save)")
        lines.append(line)
        if line == "#def_label(producer)":
            if marked and delay is None:
                lines.append("CS2R {R14,R15}, SR_CLOCKLO;[7:7:{}:5:0]")
            for i in range(n):
                rd = "RZ" if layout == "rzout" else f"R{60+i}"
                operands = ", ".join("RZ" if r is None else f"R{r}" for r in sources(layout, i))
                lines.append(f"IMAD {rd}, {operands};[7:7:{{}}:1:0:0]")
    return load_image(shell, lines), threads


def run(shell, layout, n, placement, delay, marked, reps):
    cubin, threads = image(shell, layout, n, placement, delay, marked)
    mod = checked_module(cubin)
    size = 128 * threads
    buf = mod.devmem_alloc(size)
    expected = {}
    if n and layout != "rzout":
        for warp in BARRIER_PLACEMENTS[placement][0]:
            for tid in range(warp*32, (warp+1)*32):
                values = []
                for i in range(n):
                    a, b, c = (0 if r is None else tid+r for r in sources(layout, i))
                    values.append(a*b+c)
                expected[tid*128+16] = struct.pack(f"<{n}I", *values)
    hist = collections.Counter()
    try:
        for rep in range(reps+1):
            mod.device_write(buf, b"\xa5" * size)
            mod.launch("rfprobe", grid=(1,), block=(threads,), args=[buf, 0])
            mod.synchronize()
            data = mod.device_read(buf, size)
            for offset, words in expected.items():
                if data[offset:offset+len(words)] != words:
                    raise ValueError((layout, placement, n, offset))
            start, end = struct.unpack_from("<QQ", data)
            span = (end-start) % 2**64
            if not 0 < span < 2**32:
                raise ValueError((start, end))
            if rep:
                skew = None
                if marked:
                    actors = BARRIER_PLACEMENTS[placement][0]
                    marks = [struct.unpack_from("<I", data, 128*32*w + 120)[0] for w in actors]
                    if 0xa5a5a5a5 in marks:
                        raise ValueError(("missing producer timestamp", marks))
                    skew = (marks[1] - marks[0] + 2**31) % 2**32 - 2**31
                hist[span, skew] += 1
    finally:
        mod.devmem_free(buf)
    return [[span, skew, hits] for (span, skew), hits in sorted(hist.items())]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--counts", nargs="+", type=int, default=list(range(21)))
    p.add_argument("--layouts", nargs="+", choices=LAYOUTS, default=list(LAYOUTS))
    p.add_argument("--mark-starts", action="store_true", help="also timestamp producers with original routing")
    p.add_argument("--delay", type=int, choices=[0, 1, 3, 6], help="common start and N stall-8 NOPs on producer 2")
    p.add_argument("--reps", type=int, default=40)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.reps < 1 or any(n < 0 or n > 24 for n in args.counts):
        p.error("need positive reps and counts in 0..24")
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas", barrier_id=2)
    if args.reps < 1 or min(args.counts) < 0 or max(args.counts) > 24:
        p.error("require positive reps and counts in 0..24")
    marked = args.mark_starts or args.delay is not None
    cases = []
    for placement in ("same2", "diff2"):
        for layout in args.layouts:
            for n in args.counts:
                hist = run(shell, layout, n, placement, args.delay, marked, args.reps)
                cases.append(dict(placement=placement, layout=layout, count=n, clock_hist=hist))
    data = dict(gpu="RTX 5090", marked=marked, delay=args.delay, hist_columns=["span", "producer_start_skew", "reps"], cases=cases)
    args.output.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
