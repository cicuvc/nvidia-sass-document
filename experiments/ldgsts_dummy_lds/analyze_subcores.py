"""Analyze synchronized two-warp timing, staggered issue, and 8-choose-4 placement."""

import csv
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, pvariance

HERE = Path(__file__).resolve().parent


def rows(probe, arch):
    with (HERE / f"{probe}_{arch}.csv").open() as f:
        for row in csv.DictReader(f):
            yield {k: int(v) if k != "op" else v for k, v in row.items()}


def pairings(ids):
    if not ids:
        yield ()
        return
    for i in range(1, len(ids)):
        for rest in pairings(ids[1:i] + ids[i + 1 :]):
            yield ((ids[0], ids[i]),) + rest


def placement(arch):
    data = defaultdict(list)
    overlap = []
    current = []
    for r in rows("fanout", arch):
        m = r["mask"]
        if r["warps"] == 8 and m.bit_count() == 4:
            data[m, r["n"]].append(r["next"])
            overlap.append(r["overlap"])
            current.append(r["current"])
    masks = sorted({m for m, n in data})
    assert (
        len(masks) == 70
        and len(data) == 280
        and all(len(g) == 12 for g in data.values())
    )
    print(
        "4 of 8, min common window",
        min(overlap),
        "initial fast",
        sum(t < 150 for t in current),
    )
    scores = []
    for pairs in pairings(tuple(range(8))):
        balanced = [
            m for m in masks if all(((m >> a) ^ (m >> b)) & 1 for a, b in pairs)
        ]
        assert len(balanced) == 16
        values = [[median(data[m, n]) for m in balanced] for n in range(1, 5)]
        scores.append(
            (sum(pvariance(g) for g in values), pairs, sum(t < 150 for t in values[1]))
        )
    assert len(scores) == 105
    print("lowest variance sums, pairing, fast medians at n=2", sorted(scores)[:2])
    print(
        "fast medians at n=2, best two scores",
        sorted([s[2] for s in scores], reverse=True)[:2],
    )
    for n in range(1, 5):
        for active in (4, 3, 2):
            samples = [
                v
                for m in masks
                if ((m & 15) | (m >> 4)).bit_count() == active
                for v in data[m, n]
            ]
            print(
                "n",
                n,
                "active",
                active,
                "median",
                median(samples),
                "fast",
                sum(t < 150 for t in samples),
                "/",
                len(samples),
            )


def two_warps(arch, probe):
    counts = defaultdict(Counter)
    skew = defaultdict(list)
    misses = 0
    for r in rows(probe, arch):
        shift = 8 * r.get("shift", 0)
        skew[shift].append(r["w1_start"] - r["w0_start"])
        pair = "".join("F" if r[k] < 150 else "L" for k in ("current", "next"))
        misses += (pair[0] == "F") != bool(r["invert"])
        counts[shift, r["op"], r["reverse"], r["i"], r["j"]][pair] += 1
    print(probe, "initial state mismatches", misses)
    names = {
        frozenset(["FL", "LF"]): "X",
        frozenset(["FF", "LL"]): "K",
        frozenset(["FL", "LL"]): "L",
        frozenset(["LF", "FF"]): "F",
    }
    for delay, op, rev in sorted({k[:3] for k in counts}):

        def cell(i, j):
            return names.get(frozenset(counts[delay, op, rev, i, j]), "?")

        print(
            "skew",
            min(skew[delay]),
            max(skew[delay]),
            op,
            "reverse",
            rev,
            *["".join(cell(i, j) for j in range(5)) for i in range(5)],
        )
    for i, j in ((0, 3), (1, 2), (2, 1), (3, 0), (2, 3)):
        merged = sum(
            (
                c
                for (s, op, rev, a, b), c in counts.items()
                if op != "N" and (a, b) == (i, j)
            ),
            Counter(),
        )
        print(i, j, dict(merged))


if __name__ == "__main__":
    for arch in ("sm90", "sm120"):
        print(arch)
        two_warps(arch, "subcores")
        two_warps(arch, "shifts")
        placement(arch)
