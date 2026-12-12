"""Change which warp and half-warp own each 256-byte global source segment."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import tempfile

from lane_masks import HERE, build, measure, permuted_source

SHIFTS = (256, 768)
KEYS = tuple(range(0, 128, 16))


def moved_source(hazard):
    # One runtime parameter. Only warp 0 adds this many 16 B slots.
    return permuted_source(hazard).replace(
        "    xor.b32 lane, lane, t;",
        """    setp.lt.u32 p, t, 32;
    selp.u32 lane, lane, 0, p;
    add.u32 lane, t, lane;""",
    )


def warm_source(hazard):
    # Translate every warm-up load, keep the async copy fixed.
    return (
        permuted_source(hazard)
        .replace("xor.b32 lane, lane, t;", "add.u32 lane, lane, t;")
        .replace("global.u32 z, [s];", "global.u32 z, [alt];")
        .replace("[slot], [alt], 4;", "[slot], [s], 4;")
    )


def summarize(path, move, warm):
    table = defaultdict(Counter)
    with path.open() as f:
        for r in csv.DictReader(f):
            b, k, w, d = map(
                int,
                (
                    r["shift"],
                    r["delta" if move or warm else "xor"],
                    r["warp"],
                    r["keep"],
                ),
            )
            c = table[b, k, w, d]
            masks = Counter(
                {
                    int(m, 16): int(n)
                    for m, n in (v.split("=") for v in r["masks"].split())
                }
            )
            assert sum(m.bit_count() * n for m, n in masks.items()) == int(r["bad"])
            c.update(masks)
    print("shift key warp keep source_start low16 high16 full other")
    totals = defaultdict(Counter)
    edges = Counter()
    for (b, k, w, d), c in sorted(table.items()):
        totals[k, d].update(c)
        if not move and not warm and d == 0 and (w ^ (k >> 5)) in (0, 3):
            high = (b == 256) ^ bool(k & 16)
            mask = 0xFFFF0000 if high else 0xFFFF
            edges["predicted"] += c[mask]
            edges["opposite"] += c[mask ^ 0xFFFFFFFF]
        start = (
            (b + 512 * w + (16 * k if w == 0 else 0))
            if move
            else b + 512 * (w ^ (k >> 5))
        )
        if warm:
            start = b + 512 * w
        print(
            b,
            k,
            w,
            d,
            start,
            c.pop(0xFFFF, 0),
            c.pop(0xFFFF0000, 0),
            c.pop(0xFFFFFFFF, 0),
            sum(c.values()),
        )

    if edges:
        print("edge half-warps", dict(edges))
    if warm:
        print("ldg_delta_bytes keep full partial")
        for (k, d), c in sorted(totals.items()):
            full = c.pop(0xFFFFFFFF, 0)
            print(16 * k, d, full, sum(c.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--summary", action="store_true")
    p.add_argument("--output", type=Path)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--move", action="store_true")
    group.add_argument("--warm", action="store_true")
    p.add_argument("--reps", type=int, default=16)
    args = p.parse_args()
    if args.output is None:
        args.output = HERE / (
            "warp_warm.csv"
            if args.warm
            else "warp_move.csv"
            if args.move
            else "warp_sources.csv"
        )
    if not args.summary:
        with tempfile.TemporaryDirectory() as tmp, args.output.open("w") as f:
            writer = csv.writer(f, lineterminator="\n")
            field = "delta" if args.move or args.warm else "xor"
            writer.writerow(
                f"hazard rep shift keep {field} warp warps bad masks".split()
            )
            for hazard in ("waw", "read"):
                mods = build(
                    hazard,
                    Path(tmp),
                    128,
                    source=warm_source(hazard)
                    if args.warm
                    else moved_source(hazard)
                    if args.move
                    else permuted_source(hazard),
                )
                measure(
                    hazard,
                    mods,
                    args.reps,
                    writer,
                    True,
                    shifts=SHIFTS,
                    keys=(0, 16, 32, 64, 96, 128)
                    if args.warm
                    else (0, 128, 192, 256, 320, 384, 448, 512)
                    if args.move
                    else KEYS,
                    move_first=args.move,
                    move_warm=args.warm,
                )
                f.flush()
    summarize(args.output, args.move, args.warm)
