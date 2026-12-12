"""Divergent suffixes in the cross-launch LSU history experiment."""

import csv
import random
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
FULL = 0xFFFFFFFF
SPLITS = (FULL, 0, 1, 0x80000000, 0xFFFF, 0xFFFF0000, 0x55555555, 0x7FFFFFFF)
OPS = ("LDS", "LDG", "STS", "STG")


def masks(a):
    b = FULL ^ a
    # Include a single active lane from each path where possible.
    return sorted({0, FULL, a, b, a & -a, b & -b, (a & -a) | (b & -b)})


def build(arch):
    from predicates import sources

    sys.path.insert(0, str(HERE.parent.parent))
    from assembler import assemble

    cases = {}
    marker = "    BRA #label(record)"
    start = "    CS2R {R22,R23}, SR_CLOCKLO;[7:7:{}:5:0]\n"

    def emit(key, src):
        cases[key] = assemble(src, arch=arch, strict_deps=True)

    for key, src in sources(arch).items():
        # The pressure and timing regions are identical for every case.
        src = src.replace("mask<4>)", "mask<8>)")
        src = (
            src.replace("LDC R14, #param(mask)", "LDC.64 {R14,R15}, #param(mask)")
            .replace("R15, 0x1", "R19, 0x1")
            .replace("R15, R15, R27", "R19, R19, R27")
            .replace("R16, R15, R14", "R16, R19, R14")
        )
        src = src.replace(
            "    BAR.SYNC 0;",
            """    LOP3.LUT R18, R19, R15, RZ, 0xc0;[7:7:{3}:5:1]
    ISETP.NE.AND P1, PT, R18, RZ, PT;[7:7:{}:13:1]
    BAR.SYNC 0;""",
        )
        if key in ("reset", "read"):
            emit(key, src)
            if key == "reset":
                continue
        head, rest = src.split(start, 1)
        body, rest = rest.split(marker, 1)

        def branched(first, second, after=""):
            return (
                head
                + start
                + """    BSSY B0, #label(rejoined);[7:7:{}:5:1]
    @!P1 BRA #label(other);[7:7:{}:5:1]
"""
                + first
                + """    BRA #label(sync);[7:7:{}:5:1]
#def_label(other)
"""
                + second
                + """#def_label(sync)
    BSYNC B0;[7:7:{}:5:1]
#def_label(rejoined)
"""
                + after
                + marker
                + rest
            )

        nop = "    NOP;[7:7:{}:1:1]\n"
        if key == "read":
            emit("branch", branched(nop, nop))

            # Only this separate validation kernel observes MACTIVE.
            def capture(offset):
                return f"""    BMOV.32 R24, MACTIVE;[5:7:{{}}:5:1]
    STG.E.STRONG.GPU [{{R12,R13}}+0x{offset:x}], R24;[7:7:{{5}}:5:1]
    @P0 STG.E.STRONG.GPU [{{R12,R13}}+0x6000], R4;[7:7:{{}}:5:1]
"""

            emit(
                "verify",
                branched(
                    capture(0x4000),
                    capture(0x5000),
                    """    BMOV.32 R25, MACTIVE;[5:7:{}:5:1]
    STG.E.STRONG.GPU [{R12,R13}+0x7000], R25;[7:7:{5}:5:1]
""",
                ),
            )
            continue
        assert body.count("@P0 ") == int(key[-1])
        emit("one" + key, branched(body, nop))
        # Use different dead destinations in the second path.
        other = body
        for i in range(4):
            other = other.replace(f"R{120 + i},", f"R{124 + i},")
        emit("both" + key, branched(body, other))
    return cases


def measure(cases):
    from runner import CudaModule

    mods = {k: CudaModule(v) for k, v in cases.items()}
    m = mods["read"]
    print(m.device_name, flush=True)
    out, data = m.devmem_alloc(64), m.devmem_alloc(65536)
    results = []
    try:
        m.devmem_set(data, 1, 16384)

        def fire(key, a=FULL, p=FULL):
            mods[key].launch(
                "shareprobe",
                grid=(1,),
                block=(64,),
                args=[out, data, p | (a << 32)],
                shared_mem=8192,
            )
            m.synchronize()
            t0, t1, t2, t3 = struct.unpack("<4Q", m.device_read(out, 32))
            assert t1 > t0 and t3 > t2
            return t3 - t2

        for key in mods:
            fire(key)
        for a in SPLITS:
            for p in masks(a):
                m.devmem_set(data + 0x4000, 0, 4096)
                fire("verify", a, p)
                raw = m.device_read(data + 0x4000, 0x4000)
                for lane in range(32):
                    bit = 1 << lane
                    actual = tuple(
                        struct.unpack_from("<I", raw, j * 4096 + 128 * lane)[0]
                        for j in range(4)
                    )
                    expected = (
                        a if a & bit else 0,
                        0 if a & bit else FULL ^ a,
                        32 + lane if p & bit else 0,
                        FULL,
                    )
                    assert actual == expected, (hex(a), hex(p), lane, actual, expected)
        print("verified both paths, predicates and join", flush=True)
        trials = [
            (a, p, mode, op, n, inv)
            for a in SPLITS
            for p in masks(a)
            for mode in ("one", "both")
            for op in OPS
            for n in range(1, 5)
            for inv in (0, 1)
        ]
        trials.extend(
            (a, FULL, "branch", "NOP", 1, inv) for a in SPLITS for inv in (0, 1)
        )
        trials *= 4
        random.Random(42).shuffle(trials)
        for a, p, mode, op, n, inv in trials:
            fire("reset")
            if inv:
                fire("read")
            t = fire(mode if mode == "branch" else mode + op + str(n), a, p)
            u = fire("read")
            results.append((f"{a:08x}", f"{p:08x}", mode, op, n, inv, t, u))
    finally:
        m.devmem_free(data)
        m.devmem_free(out)
    return results


def save(arch, results):
    with (HERE / f"divergence_{arch}.csv").open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["split", "mask", "mode", "op", "n", "invert", "current", "next"])
        w.writerows(results)


def summarize(arch):
    counts = defaultdict(Counter)
    errors = []
    setup_misses = 0
    with (HERE / f"divergence_{arch}.csv").open() as f:
        for r in csv.DictReader(f):
            pair = "".join("F" if int(r[k]) < 150 else "L" for k in ("current", "next"))
            counts[
                int(r["split"], 16), int(r["mask"], 16), r["mode"], r["op"], int(r["n"])
            ][pair] += 1
            a, p = int(r["split"], 16), int(r["mask"], 16)
            paths = {"one": [a], "both": [a, FULL ^ a], "branch": []}[r["mode"]]
            # A skipped arm issues nothing. An executing arm with an empty
            # effective predicate behaves like a dummy LDS for these opcodes.
            steps = int(r["n"]) * sum(
                bool(path) and (r["op"] == "LDS" or not (path & p)) for path in paths
            )
            fast = pair[0] == "F"
            setup_misses += fast != bool(int(r["invert"]))
            expected_fast = not fast if steps % 4 == 0 else fast and steps % 4 == 1
            if (pair[1] == "F") != expected_fast:
                errors.append(r)
    print(
        arch,
        "pairs",
        sum(sum(c.values()) for c in counts.values()),
        "setup misses",
        setup_misses,
        "transition misses",
        len(errors),
        errors[:3],
    )
    names = {
        frozenset(["FL", "LF"]): "X",
        frozenset(["FF", "LL"]): "K",
        frozenset(["FL", "LL"]): "L",
    }
    for a in SPLITS:
        print(arch, f"{a:08x}", "NOP", dict(counts[a, FULL, "branch", "NOP", 1]))
        for p in masks(a):
            print(
                f"{p:08x}",
                *[
                    "".join(
                        names.get(frozenset(counts[a, p, mode, op, n]), "?")
                        for n in range(1, 5)
                    )
                    for mode in ("one", "both")
                    for op in OPS
                ],
            )
    return counts


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent.parent / "assembler"))
    if "--summary" not in sys.argv:
        save(
            "sm120_repeat" if "--repeat" in sys.argv else "sm120",
            measure(build("sm120")),
        )
    for arch in ("sm120", "sm120_repeat", "sm90"):
        if (HERE / f"divergence_{arch}.csv").exists():
            summarize(arch)
