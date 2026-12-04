"""Measure FFMA -> IMAD and older IMAD -> IADD in one GB202 issue window.

F and H produce distinct words. Consumers x and y select the fresh words
with mask bits 0 and 1, respectively. Clear bits select settled words of the
same value and register parity. Each histogram records clocks across the
entire timed block and a separate incorrect-frame bit mask for each edge.
"""
import argparse
from collections import Counter
import gzip
import itertools
import json
from pathlib import Path
import random
import struct
import tempfile

from probe_fixed_raw_mio_return import checked_module, load_image, native_template

FLOAT_BITS = 0x3F812345
INT_BITS = 0x01012345
ADDEND = 0x101
MASK = 0xFFFFFFFF
SETTLE = "[7:7:{}:8:0]"
STRIDE = 512


def program(frames, order, layout, slot, middle, distance, tail, mask, pad, lead=1, unique=False):
    pf, ph = (int(c == "O") for c in layout)
    fref, href = 24 + pf, 26 + ph
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        f"IMAD.WIDE.U32 {{R8,R9}}, R4, {STRIDE}, {{R2,R3}};[7:7:{{1,2}}:8:0]",
        f"IADD3 R14, R4, {FLOAT_BITS:#x}, RZ;{SETTLE}",
        f"IADD3 R17, R4, {INT_BITS:#x}, RZ;{SETTLE}",
        f"MOV32I R20, {ADDEND:#x};{SETTLE}",
        f"IADD3 R{fref}, R4, {FLOAT_BITS + 0x800000:#x}, RZ;{SETTLE}",
        f"IMAD R{href}, R17, 0x3, RZ;{SETTLE}",
    ]
    for i in range(frames):
        if unique:
            lines.append(f"MOV R{128 + 2 * i + pf}, R{fref};{SETTLE}")
            lines.append(f"MOV R{160 + 2 * i + ph}, R{href};{SETTLE}")
        for base, parity in ((32, pf), (64, ph)):
            lines.append(f"MOV32I R{base + 2*i + parity}, {0x21330000 + base + i:#x};{SETTLE}")
    lines += ["NOP;[7:7:{0}:8:0]"] + ["NOP;[7:7:{}:1:0]"] * pad
    lines.append("CS2R {R10,R11}, SR_CLOCKLO;[7:7:{}:1:0]")
    outputs = []
    for i in range(frames):
        f, h = 32 + 2*i + pf, 64 + 2*i + ph
        cx, cy = 96 + 2*i, 97 + 2*i
        # Controls retain the producers and the consumer source parity. The two
        # independent taps also have the exact bits of the respective result.
        fx = 128 + 2*i + pf if unique else fref
        hy = 160 + 2*i + ph if unique else href
        x = f if mask & 1 else fx
        y = h if mask & 2 else hy
        hx = f"IMAD R{cx}, R{x}, 0x5, RZ" if slot == "a" else f"IMAD R{cx}, R20, 0x5, R{x}"
        ops = {"F": f"FFMA R{f}, R14, 0f40000000, RZ",
               "H": f"IMAD R{h}, R17, 0x3, RZ",
               "x": hx, "y": f"IADD R{cy}, PT, R{y}, R20"}
        for event, stall in zip(order, (lead, middle, distance, tail)):
            lines.append(f"{ops[event]};[7:7:{{}}:{stall}:0]")
        outputs.extend((f, h, cx, cy))
    lines += ["CS2R {R12,R13}, SR_CLOCKLO;[7:7:{}:8:0]"] + ["NOP;[7:7:{}:8:0]"] * 8
    for i, reg in enumerate([10, 12, *outputs]):
        lines.append(f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+{4*i}], R{reg};{SETTLE}")
    return lines


def phase_cases(args):
    # f/h denote independent producers; x consumes F and y consumes H.
    # Hold the nominal recurrence period constant while sliding one entire pair.
    for gx, gy, phase in itertools.product(args.fx, args.hy, args.phases):
        times = {0: "F", gx: "x", phase: "H", phase + gy: "y"}
        if len(times) != 4:
            continue  # a single SMSP cannot issue two instructions in the same slot
        ticks = sorted(times)
        order = "".join(times[t] for t in ticks)
        if set(order[:2]) != {"F", "H"}:
            continue
        lead, middle, distance = [b - a for a, b in zip(ticks, ticks[1:])]
        tail = args.period - (ticks[-1] - ticks[0])
        if not all(1 <= w <= 7 for w in (lead, middle, distance, tail)):
            continue
        for frames, layout, slot, mask, pad in itertools.product(
            args.frames, args.layouts, args.slots, range(4), args.pad
        ):
            yield frames, order, layout, slot, middle, distance, tail, mask, pad, lead, args.unique


def measure(template, case, reps):
    frames, order, layout, slot, middle, distance, tail, mask, pad, lead, unique = case
    mod = checked_module(load_image(template, program(*case)))
    buf = mod.devmem_alloc(STRIDE * 32)
    row = struct.Struct(f"<{2 + 4 * frames}I")
    hist = Counter()
    examples = {}
    try:
        for rep in range(reps + 1):
            mod.devmem_set(buf, 0xA5A5A5A5, STRIDE * 8)
            mod.launch("rfprobe", grid=(1,), block=(32,), args=[buf, 0])
            mod.synchronize()
            data = mod.device_read(buf, STRIDE * 32)
            times = set()
            failures = [0, 0]
            for lane in range(32):
                start, end, *out = row.unpack_from(data, lane * STRIDE)
                times.add((end - start) & MASK)
                f, h = FLOAT_BITS + lane + 0x800000, (INT_BITS + lane) * 3
                x = (5*f if slot == "a" else 5*ADDEND + f) & MASK
                for i in range(frames):
                    fp, hp, xp, yp = out[4*i : 4*i+4]
                    if (fp, hp) != (f, h):
                        raise ValueError(("producer", case, i, lane, fp, hp))
                    for edge, (got, expected) in enumerate(((xp, x), (yp, h + ADDEND))):
                        if got != expected:
                            if not mask & (1 << edge):
                                raise ValueError(("independent tap", case, i, lane, edge, got, expected))
                            failures[edge] |= 1 << i
                            if rep:
                                examples.setdefault(str(edge), [i, lane, got, expected])
            span, = times
            if not 0 < span < 2**31:
                raise ValueError(("clock", case, span))
            if rep:
                hist[(span, *failures)] += 1
    finally:
        mod.devmem_free(buf)
    return dict(zip(("frames", "order", "layout", "slot", "middle", "distance", "tail", "mask", "pad", "lead", "unique"), case),
                hist=[[*key, n] for key, n in sorted(hist.items())], examples=examples)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frames", type=int, nargs="+", default=[8])
    p.add_argument("--orders", choices=("FHxy", "HFxy", "FHyx", "HFyx"), nargs="+", default=["FHxy"])
    p.add_argument("--layouts", choices=("EE", "EO", "OE", "OO"), nargs="+", default=["EO"])
    p.add_argument("--slots", choices=("a", "c"), nargs="+", default=["a"])
    p.add_argument("--middle", nargs="+", type=int, default=[3])
    p.add_argument("--phase-scan", action="store_true")
    p.add_argument("--unique", action="store_true", help="one precomputed reference per frame and edge")
    p.add_argument("--fx", nargs="+", type=int, default=[4, 5])
    p.add_argument("--hy", nargs="+", type=int, default=[4, 5])
    p.add_argument("--phases", nargs="+", type=int, default=[-3, -2, -1, 1, 2, 3])
    p.add_argument("--period", type=int, default=10)
    p.add_argument("--distance", nargs="+", type=int, default=[1])
    p.add_argument("--tail", nargs="+", type=int, default=[1])
    p.add_argument("--pad", nargs="+", type=int, default=[0])
    p.add_argument("--reps", type=int, default=12)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    if not (1 <= min(args.frames) <= max(args.frames) <= 16 and args.reps > 0):
        p.error("frames must be 1..16 and reps positive")
    if not all(1 <= s <= 7 for s in args.middle + args.distance + args.tail) or min(args.pad) < 0:
        p.error("instruction stalls must be 1..7 and pads nonnegative")
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas", live_regs=196 if args.unique else 132)
    if args.phase_scan:
        cases = list(phase_cases(args))
    else:
        cases = list(itertools.product(args.frames, args.orders, args.layouts, args.slots, args.middle,
                                       args.distance, args.tail, range(4), args.pad, [1], [args.unique]))
    if not cases:
        p.error("no encodable schedules for these gaps and phases")
    random.Random(5090).shuffle(cases)
    results = [measure(shell, case, args.reps) for case in cases]
    payload = dict(gpu="RTX 5090", reps=args.reps, hist_columns=["clocks", "x_failed_frame_mask", "y_failed_frame_mask", "launches"], results=results)
    args.output.write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
