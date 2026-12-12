"""Measure the location of WAW/WAR failures while shifting the global pointer."""

import argparse
from collections import Counter
import csv
from pathlib import Path
import tempfile

import numpy as np

from patch_order import build, HERE, ptx

SHIFTS = (0, 16, 64, 112, 128, 256, 384, 512, 768, 1280, 1792)
GRID = 1024
N = GRID * 128


def permuted_source(hazard):
    # Keep the warm-up load fixed. Only cp.async sees the XOR permutation.
    code = ptx(hazard, 128).replace(".u64 src)", ".u64 src, .param .u64 perm)")
    code = code.replace(
        "    .reg .b32 waste",
        "    .reg .b64 alt, key;\n    .reg .b32 lane;\n    .reg .b32 waste",
    )
    code = code.replace(
        "    mad.wide.u32 s, t",
        """    ld.param.u64 key, [perm];
    cvt.u32.u64 lane, key;
    xor.b32 lane, lane, t;
    mad.wide.u32 alt, lane, 16, s;
    mad.wide.u32 s, t""",
    )
    return code.replace("[slot], [s], 4;", "[slot], [alt], 4;")


def measure(
    hazard,
    mods,
    reps,
    writer,
    permute,
    *,
    shifts=None,
    keys=None,
    move_first=False,
    move_warm=False,
):
    first = mods[3]
    assert "5090" in first.device_name
    idx = np.arange(N, dtype=np.uint32)
    old = idx + 0x11000000
    extra = 4 * max(keys) if move_first or move_warm else 0
    src = np.arange(512 + max(SHIFTS) // 4 + extra, dtype=np.uint32) + 0xA5000000
    base = first.devmem_alloc(src.nbytes + 131071)
    data = (base + 131071) & ~131071
    out = first.devmem_alloc(N * 8)
    try:
        assert data % 131072 == 0
        first.device_write(data, src.tobytes())
        if shifts is None:
            shifts = (16, 128) if permute else SHIFTS
        if keys is None:
            keys = (0, 8, 16, 24, 31) if permute else (0,)
        assert all(0 <= b <= max(SHIFTS) and b % 4 == 0 for b in shifts)
        assert all(
            k >= 0 and (move_first or move_warm or k < 128) and (permute or k == 0)
            for k in keys
        )

        def source_index(key):
            t = idx % 128
            if move_warm:
                return t
            return np.where(t < 32, t + key, t) if move_first else t ^ key

        expected = {
            (b, key): src[source_index(key) * 4 + b // 4]
            for b in shifts
            for key in keys
        }
        # Randomize launch order. The offset affects both LDG and LDGSTS.
        # The key affects either preheating alone or LDGSTS alone.
        rng = np.random.default_rng(120)
        cases = [(b, k, key) for b in shifts for k in mods for key in keys]
        for rep in range(reps):
            rng.shuffle(cases)
            for shift, keep, key in cases:
                m = mods[keep]
                m.devmem_set(out, 0xBAD0BAD0, 2 * N)
                m.launch(
                    "overwrite",
                    grid=(GRID,),
                    block=(128,),
                    args=[out, data + shift] + ([key] if permute else []),
                )
                m.synchronize()
                x, y = (
                    np.frombuffer(m.device_read(out, N * 8), dtype="<u4")
                    .reshape(-1, 2)
                    .T
                )
                new = expected[shift, key]
                assert np.all((x == old) | (x == new))
                if hazard == "waw":
                    assert np.array_equal(x, y)
                    bad = x != new
                else:
                    assert np.array_equal(y, new)
                    bad = x != old
                masks = np.packbits(bad, bitorder="little").view("<u4")
                for warp in range(4):
                    subset = masks[warp::4]
                    count = Counter(subset[subset != 0].tolist())
                    writer.writerow(
                        [
                            hazard,
                            rep,
                            shift,
                            keep,
                            *([key] if permute else []),
                            warp,
                            len(subset),
                            sum(m.bit_count() * v for m, v in count.items()),
                            " ".join(f"{k:08x}={v}" for k, v in sorted(count.items())),
                        ]
                    )
    finally:
        first.devmem_free(base)
        first.devmem_free(out)


def summarize(path):
    counts = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            shift, keep, xor = (
                int(row["shift"]),
                int(row["keep"]),
                int(row.get("xor", 0)),
            )
            counter = counts.setdefault((keep, shift, xor), Counter())
            values = {
                int(m, 16): int(n)
                for m, n in (v.split("=") for v in row["masks"].split())
            }
            assert sum(m.bit_count() * n for m, n in values.items()) == int(row["bad"])
            assert sum(values.values()) <= int(row["warps"])
            counter.update(values)
    print("Pooled waw and read. Each mask bit corresponds to one lane.")
    print("keep shift xor full partial by128 by256 by512 fixed8 top partial masks")
    totals = {}
    for (keep, shift, xor), c in sorted(counts.items()):
        full = c.pop(0xFFFFFFFF, 0)
        # Reorder lane bits into increasing global address order. Within one warp
        # the first source is shift + 512*warp from the aligned allocation.
        aligned = Counter()
        for mask, n in c.items():
            changes = [
                i
                for i in range(1, 32)
                if ((mask >> ((i - 1) ^ xor)) ^ (mask >> (i ^ xor))) & 1
            ]
            for width in (128, 256, 512):
                if all((shift + 16 * i) % width == 0 for i in changes):
                    aligned[width] += n
            if all(((mask >> i) & 255) in (0, 255) for i in range(0, 32, 8)):
                aligned["fixed8"] += n
        aligned["partial"] = sum(c.values())
        aligned["full"] = full
        totals.setdefault(keep, Counter()).update(aligned)
        if shift % 128:
            totals.setdefault(f"{keep} unaligned", Counter()).update(aligned)
        print(
            keep,
            shift,
            xor,
            full,
            sum(c.values()),
            aligned[128],
            aligned[256],
            aligned[512],
            aligned["fixed8"],
            " ".join(f"{m:08x}={n}" for m, n in c.most_common(3)),
        )
    for keep, total in totals.items():
        print(keep, dict(total))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reps", type=int, default=32)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--permute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if args.output is None:
        args.output = HERE / ("lane_xor.csv" if args.permute else "lane_masks.csv")
    if not args.summary:
        with args.output.open("w") as f, tempfile.TemporaryDirectory() as tmp:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(
                [
                    "hazard",
                    "rep",
                    "shift",
                    "keep",
                    *(["xor"] if args.permute else []),
                    "warp",
                    "warps",
                    "bad",
                    "masks",
                ]
            )
            for name in ("waw", "read"):
                source = permuted_source(name) if args.permute else None
                measure(
                    name,
                    build(name, Path(tmp), 128, source=source),
                    args.reps,
                    writer,
                    args.permute,
                )
                f.flush()
    summarize(args.output)
