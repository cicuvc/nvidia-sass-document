"""Two synchronized warps. Vary the number of extra requests from each."""

import csv
import random
import struct
import sys

from pathlib import Path

HERE = Path(__file__).resolve().parent


def writer(src, op, i, j, cut, shift=0):
    def burst(n, delay):
        time1 = "    CS2R {R28,R29}, SR_CLOCKLO;[7:7:{}:5:0]"
        time2 = "    CS2R {R30,R31}, SR_CLOCKLO;[7:7:{}:5:0]"
        # Allow BAR to block before sampling the first clock. Check skew in the CSV.
        lines = (
            ["    BAR.SYNC 1;[7:7:{}:5:1]"]
            + ["    NOP;[7:7:{}:5:1]"] * 4
            + ["    NOP;[7:7:{}:8:1]"] * delay
            + [time1]
        )
        for k in range(n):
            inst = dict(
                D="@!PT LDS RZ, [RZ]",
                S=f"LDS R{120 + k}, [RZ]",
                H=f"SHFL.BFLY PT, R{120 + k}, RZ, 0x1, 0x1f",
                N="NOP",
            )[op]
            lines.append("    " + inst + ";[7:7:{}:1:1]")
        lines += ["    NOP;[7:7:{}:1:1]"] * (4 - n)
        return "\n".join(lines + [time2]) + "\n"

    marker = "    BRA #label(record);"
    src = src.replace(marker, burst(j, max(0, shift)) + marker)
    marker = f"    LDS R{40 + cut}, [R26];"
    assert src.count(marker) == 1, marker
    src = src.replace(marker, burst(i, max(0, -shift)) + marker)
    return src.replace(
        "    EXIT;",
        "    STG.E.128.STRONG.GPU [{R6,R7}+0x20], {R28,R29,R30,R31};[7:0:{}:8:0]\n    EXIT;",
    )


def series():
    for cut in (44,):
        for op in "DNSH":
            for i in range(5):
                for j in range(5):
                    yield op, i, j, cut


def build(arch):
    sys.path.insert(0, str(HERE.parent.parent))
    from assembler import assemble
    from predicates import sources

    src = sources(arch)
    cases = {}
    for reverse in (0, 1):

        def emit(key, s):
            if reverse:
                s = s.replace("ISETP.EQ.AND P2", "ISETP.NE.AND P2")
            cases[reverse, key] = assemble(s, arch=arch, strict_deps=True)

        for key in ("read", "reset"):
            emit(key, src[key])
        for key in series():
            emit(key, writer(src["read"], *key))
    return cases


def measure(cases):
    from runner import CudaModule

    mods = {k: CudaModule(v) for k, v in cases.items()}
    m = mods[0, "read"]
    print(m.device_name, flush=True)
    out, data = (m.devmem_alloc(size) for size in (64, 65536))
    results = []
    try:
        m.devmem_set(data, 1, 16384)

        def fire(key):
            mods[key].launch(
                "shareprobe",
                grid=(1,),
                block=(64,),
                args=[out, data, 0],
                shared_mem=8192,
            )
            m.synchronize()
            return struct.unpack("<8Q", m.device_read(out, 64))

        for key in mods:
            fire(key)
        trials = [
            (key, inv) for key in cases if isinstance(key[1], tuple) for inv in (0, 1)
        ] * 6
        random.Random(42).shuffle(trials)
        for key, inv in trials:
            rev, params = key
            fire((rev, "reset"))
            if inv:
                fire((rev, "read"))
            a, b, c, d, e, f, g, h = fire(key)
            assert b > a and d > c and f > e and h > g
            t = fire((rev, "read"))
            if rev:
                a, b, c, d, e, f, g, h = c, d, a, b, g, h, e, f
                t = t[2:4] + t[:2] + t[4:]
            results.append(
                (
                    *params,
                    rev,
                    inv,
                    d - c,
                    t[3] - t[2],
                    c - a,
                    e - a,
                    f - a,
                    g - a,
                    h - a,
                )
            )
    finally:
        for ptr in (out, data):
            m.devmem_free(ptr)
    return results


def save(arch, results, prefix="subcores", field="cut"):
    with (HERE / f"{prefix}_{arch}.csv").open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "op",
                "i",
                "j",
                field,
                "reverse",
                "invert",
                "current",
                "next",
                "start",
                "w0_start",
                "w0_end",
                "w1_start",
                "w1_end",
            ]
        )
        w.writerows(results)


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent.parent / "assembler"))
    save("sm120", measure(build("sm120")))
