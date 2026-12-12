"""Validate the recorded measurements and report consecutive-launch transitions."""

import csv
from collections import defaultdict, Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(test, arch):
    with (HERE / f"{test}_sm{arch}.csv").open() as f:
        return list(csv.DictReader(f))


def summarize(arch):
    print("sm", arch)
    q = {
        (int(r["warps"]), r["pattern"], int(r["n"])): int(r["median"])
        for r in read("queues", arch)
    }
    for w in (1, 4):
        print(
            "first above frontend slope",
            w,
            {
                op: next(
                    (n for n in range(1, 21) if q[w, op, n] > q[w, op, 0] + 2 * n), None
                )
                for op in "GSHDW"
            },
        )
    for pre in (3, 6, 10):
        print(
            "wide stores",
            pre,
            "first suffix cost",
            [q[1, f"W{pre}_{op}", 1] - q[1, f"W{pre}_{op}", 0] for op in "GSHDN"],
        )
    pressure = {
        r["sequence"]: int(r["median"])
        for r in read("pressure", arch)
        if r["delay"] == "64"
    }
    print(
        "first blocked under flood",
        {
            op: next(n for n in range(2, 12) if pressure[op * n] > 5 + 2 * n)
            for op in "GS"
        },
    )
    capture = read("latch", arch)
    assert len(capture) == 540
    for r in capture:
        assert (
            int(r["old"]) + int(r["new"]) == 288
            and int(r["other"]) == int(r["bad_copy"]) == 0
        )
        if r["overwrite"] == "control":
            assert int(r["old"]) == 288
    for p in (0, 2, 4, 8):
        for mode in ("before", "after"):
            limits = [
                min(
                    (
                        int(r["n"])
                        for r in capture
                        if int(r["wide_prefix"]) == p
                        and r["overwrite"] == mode
                        and r["filler"] == op
                        and int(r["old"]) == 288
                    ),
                    default=">8",
                )
                for op in "DHSTN"
            ]
            print("STS old", p, mode, limits)
    period = read("period", arch)
    for v in ("base", "H", "D", "extraS", "extraN"):
        print(
            "fast samples", v, [int(r["under150"]) for r in period if r["variant"] == v]
        )
    rows = read("history", arch)
    assert len(rows) == 7680
    # Use the actual launch order, including switches to and from N1.
    transitions = defaultdict(Counter)

    def state(r):
        return "F" if int(r["span"]) < 150 else "L"

    for a, b in zip(rows, rows[1:]):
        transitions[a["launched"]][state(a) + state(b)] += 1
    labels = {
        frozenset(["FL", "LF"]): "flip",
        frozenset(["FF", "LL"]): "keep",
        frozenset(["FL", "LL"]): "long",
    }
    for op in dict.fromkeys(key[0] for key in transitions):
        print(
            op,
            *[
                labels.get(
                    frozenset(transitions[op + str(n)]), dict(transitions[op + str(n)])
                )
                for n in range(1, 5)
            ],
        )
    for op in "SDHVXYZU":
        print(op, *[dict(transitions[op + str(n)]) for n in range(1, 5)])


if __name__ == "__main__":
    for arch in (90, 120):
        summarize(arch)
