#!/usr/bin/env python3
"""Replay the original scalar GPR dependency-chain bodies in a native GB202 cubin."""
import argparse
from collections import Counter
import gzip
import json
import struct
import tempfile
from pathlib import Path

import probe_fixed_issue_to_use as scalar
import probe_fixed_hi_ra_issue_to_use as hi
import probe_fixed_wide_cross_issue_to_use as wide
from probe_fixed_raw_mio_return import native_template, checked_module, load_image
from probe_alu_to_imad_raw import loop_program, sample_inputs, SETTLE
from assembler.runner import reset_context


def body(source):
    lines = source.splitlines()[1:-1]
    return [s.replace("#param(out)", "c[0x0][0x380]").replace(
        "#spec_const(SLOT_DEFAULT_CDESC)", "c[0x0][0x358]").replace("EXIT;", "NOP;")
            for s in lines]


def sample(template, source, nwords, reps):
    module = checked_module(load_image(template, body(source)))
    hist = Counter()
    buf = module.devmem_alloc(32)
    try:
        for rep in range(reps + 1):
            module.device_write(buf, b'\xa5' * 32)
            module.launch("rfprobe", grid=(1,), block=(1,), args=[buf, 0])
            module.synchronize()
            start, end, *values = struct.unpack("<QQ" + "I" * nwords,
                                                module.device_read(buf, 16 + nwords * 4))
            if rep:
                hist[(*values, (end - start) % 2**64)] += 1
    finally:
        module.devmem_free(buf)
    return [[*k, n] for k, n in sorted(hist.items())]


def wide_expected(half, consumer, steps):
    if consumer not in ("FADD", "HADD2"):
        return 1 + steps * (8 if half == "low" else 1)
    fmt, word = ("f", "I") if consumer == "FADD" else ("e", "H")
    value = struct.unpack("<" + word, struct.pack("<" + fmt, 1))[0]
    for _ in range(steps):
        x, = struct.unpack("<" + fmt, struct.pack("<" + word, value + (half == "low")))
        value, = struct.unpack("<" + word, struct.pack("<" + fmt, x + 1))
    return value if consumer == "FADD" else value | value << 16


def cases():
    for name in scalar.OPS:
        if name == "LOP3":  # original LUT control has no numerical oracle
            continue
        for count in (64, 128):
            for gap in range(1, 9):
                for mode in ("dep", "ind", "nop"):
                    steps = count * 8
                    expected = scalar.expected_dep(name, steps) if mode == "dep" else None
                    yield ("self", name, mode, gap, count, 8, expected, 2,
                           scalar.source(name, mode, gap, count, 8))
    for half in ("low", "high"):
        for consumer in wide.CONSUMERS:
            for gap in range(1, 9):
                for ind in (False, True):
                    expected = wide_expected(half, consumer, 1 if ind else 1024)
                    if ind and half == "low":
                        # Independent consumer reads its constant R44, without the WIDE bias.
                        expected = wide_expected("high", consumer, 1)
                    yield ("wide." + half, consumer, "ind" if ind else "dep", gap, 32, 32,
                           [expected], 1, wide.source(half, consumer, gap, 32, 32, ind))
    for count in (8, 16, 20):
        for gap in range(1, 9):
            yield ("hi.Ra", "IMAD.HI", "dep", gap, count, 64, [0], 1,
                   hi.source(gap, count, 64))


# Near 0x3f803c00 an increment of the low bit is simultaneously an integer
# +1, one FP32 ULP and one ULP of the low FP16 lane (high FP16 lane fixed).
# 256 pairs keep the entire trajectory inside both chosen binades.
MIXED = {
    "IADD": "IADD {dst}, PT, {src}, R60",
    "IADD3": "IADD3 {dst}, {src}, R60, RZ",
    "FADD": "FADD {dst}, {src}, R25",
    "FFMA": "FFMA {dst}, {src}, R26, R25",
    "IMAD": "IMAD {dst}, {src}, R60, R60",
    "HADD2": "HADD2 {dst}, {src}, R27",
}


def warp_samples(template, lines, reps, expected=None):
    # Make every lane's result observable. Compute addresses after the clock
    # endpoint so that both the loop and its PC match the one-lane run.
    pos = next(i for i, line in enumerate(lines) if line.startswith("STG."))
    tail = ["S2R R70, SR_TID.X;[5:7:{}:1:1]",
            "IMAD.WIDE.U32 {R72,R73}, R70, 0x10, {R6,R7};[7:7:{5}:8:1]"]
    tail += [s.replace("{R6,R7}", "{R72,R73}") for s in lines[pos:]]
    mod = checked_module(load_image(template, lines[:pos] + tail))
    buf = mod.devmem_alloc(32 * 16)
    hist = Counter()
    try:
        for rep in range(reps + 1):
            mod.device_write(buf, b'\xa5' * 512)
            mod.launch("rfprobe", grid=(1,), block=(32,), args=[buf, 0])
            mod.synchronize()
            data = mod.device_read(buf, 512)
            rows = list(struct.iter_unpack("<3I4x", data))
            value, start, end = rows[0]
            sample = (value, (end - start) & 0xffffffff)
            if expected is None:
                if len(set(rows)) != 1:
                    raise ValueError(("divergent lane samples", set(rows)))
            else:
                if any((a, b) != (start, end) for _, a, b in rows):
                    raise ValueError(("divergent lane clocks", rows))
                failed = sum(1 << lane for lane, (v, _, _) in enumerate(rows) if v != expected)
                sample += (failed,)
            if rep:
                hist[sample] += 1
    finally:
        mod.devmem_free(buf)
    return [[*values, n] for values, n in sorted(hist.items())]


def mixed_chains(template, reps, full_warp):
    results = []
    setup = [f"MOV32I R{reg}, {val:#x};{SETTLE}" for reg, val in
             ((25, 0x34000000), (26, 0x3f800000), (27, 0x1400))]
    for producer, op in MIXED.items():
        reset_context()
        print(producer, flush=True)
        inst = op.format(dst="R40", src="R50")
        for observer, use in MIXED.items():
            for gap in range(1, 9):
                for pad in range(4):
                    seed = (0x3f803c00, 0x3fa03c40)[pad % 2]
                    for independent in (False, True):
                        consume = use.format(dst="R50", src="R42" if independent else "R40")
                        lines = loop_program(inst, consume, gap, seed, setup, pad, loops=16)
                        hist = (warp_samples(template, lines, reps) if full_warp else
                                sample_inputs(template, lines, 3, reps, (0,))[0])
                        expected = seed + (1 if independent else 512)
                        if (independent or gap == 8) and any(v != expected for v, _, _ in hist):
                            raise ValueError((producer, observer, gap, independent, hist))
                        results.append(dict(producer=producer, observer=observer, gap=gap,
                                            pad=pad, seed=seed, independent=independent,
                                            expected=expected, hist=hist))
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    p.add_argument("--reps", type=int, default=8)
    p.add_argument("--full-warp", action="store_true", help="read all 32 lanes of mixed chains")
    p.add_argument("--mixed", action="store_true", help="run all 36 Ra arithmetic pairs")
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    if args.full_warp and not args.mixed:
        p.error("--full-warp requires --mixed")
    if args.reps < 1:
        p.error("--reps must be positive")
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), args.ptxas)
    if args.mixed:
        data = dict(gpu="RTX 5090", reps=args.reps, columns=["result", "loop clocks", "launches"],
                    lanes=32 if args.full_warp else 1, cases=mixed_chains(template, args.reps, args.full_warp))
        args.output.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))
        return
    results = []
    prev = None
    for kind, name, mode, gap, count, loops, expected, width, src in cases():
        if (kind, name) != prev:
            reset_context()
            print(kind, name, flush=True)
            prev = kind, name
        hist = sample(template, src, width, args.reps)
        if expected is not None and (gap == 8 or mode == "ind"):
            if any(row[:-2] != list(expected) for row in hist):
                raise ValueError((kind, name, mode, gap, expected, hist))
        results.append(dict(kind=kind, name=name, mode=mode, gap=gap, count=count,
                            loops=loops, expected=expected, hist=hist))
    data = dict(gpu="RTX 5090", reps=args.reps, columns=["result word(s)", "loop clocks",
                                                         "launches"], cases=results)
    args.output.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))


if __name__ == "__main__":
    main()
