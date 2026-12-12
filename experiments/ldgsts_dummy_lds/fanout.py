"""Measure the next two-warp readout after one to four SMSPs inject requests."""

import csv
import random
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def writer(src, n):
    # Warp 0 keeps four bank-conflicted LDS for after the burst.
    src = src.replace("R15, R15, R27", "R15, R15, R5")
    src = src.replace(
        "    BAR.SYNC 0;",
        """    ISETP.GT.AND P1, PT, R5, 0x1, PT;[7:7:{}:13:1]
    BAR.SYNC 0;""",
    )
    src = src.replace(
        "    @P2 BRA", "    @P1 BRA #label(start);[7:7:{}:5:1]\n    @P2 BRA"
    )
    src = src.replace("    BRA #label(record);", "    BRA #label(start);")
    head, rest = src.split("    LDS R84,", 1)
    flood, tail = rest.split("#def_label(record)", 1)
    tail = tail.replace(
        "    EXIT;",
        "    BRA #label(write);[7:7:{}:5:1]\n#def_label(write)\n    STG.E.128.STRONG.GPU [{R6,R7}+0x100], {R28,R29,R30,R31};[7:0:{}:8:0]\n    EXIT;",
    )
    return (
        head
        + "#def_label(start)\n    BAR.SYNC 1;[7:7:{}:5:1]\n"
        + "    NOP;[7:7:{}:5:1]\n" * 4
        + """    @!P0 BRA #label(skip);[7:7:{}:5:1]
    CS2R {R28,R29}, SR_CLOCKLO;[7:7:{}:5:0]
"""
        + "    @!PT LDS RZ, [RZ];[7:7:{}:1:1]\n" * n
        + "    NOP;[7:7:{}:1:1]\n" * (4 - n)
        + """    CS2R {R30,R31}, SR_CLOCKLO;[7:7:{}:5:0]
    BRA #label(resume);[7:7:{}:5:1]
#def_label(skip)
    CS2R {R28,R29}, SR_CLOCKLO;[7:7:{}:5:0]
"""
        + "    NOP;[7:7:{}:1:1]\n" * 4
        + """    CS2R {R30,R31}, SR_CLOCKLO;[7:7:{}:5:0]
    BRA #label(resume);[7:7:{}:5:1]
#def_label(resume)
    @P1 BRA #label(write);[7:7:{}:5:1]
    @!P2 BRA #label(record);[7:7:{}:5:1]
    LDS R84,"""
        + flood
        + "#def_label(record)"
        + tail
    )


def build(arch):
    sys.path.insert(0, str(HERE.parent.parent))
    from assembler import assemble
    from predicates import sources

    src = sources(arch)
    cases = {
        k: assemble(src[k], arch=arch, strict_deps=True) for k in ("reset", "read")
    }
    for n in range(1, 5):
        cases[n] = assemble(writer(src["read"], n), arch=arch, strict_deps=True)
    return cases


def measure(cases):
    from runner import CudaModule

    mods = {k: CudaModule(v) for k, v in cases.items()}
    m = mods["read"]
    print(m.device_name, flush=True)
    out, data = (m.devmem_alloc(size) for size in (512, 65536))
    results = []
    try:
        m.devmem_set(data, 1, 16384)

        def fire(key, w=2, mask=0):
            mods[key].launch(
                "shareprobe",
                grid=(1,),
                block=(32 * w,),
                args=[out, data, mask],
                shared_mem=8192,
            )
            m.synchronize()
            a, b, c, d = struct.unpack("<4Q", m.device_read(out, 32))
            assert b > a and d > c
            return d - c

        for key in mods:
            fire(key)
        # Enumerate all four-out-of-eight choices, plus singletons, pairs,
        # empty and all-eight controls. Use a fixed CTA size for the main contrast.
        trials = [
            (w, mask, n, inv)
            for w in (2, 4, 8)
            for mask in range(1 << w)
            if w < 8 or mask.bit_count() in (0, 1, 2, 4, 8)
            for n in range(1, 5)
            for inv in (0, 1)
        ] * 6
        random.Random(42).shuffle(trials)
        for w, mask, n, inv in trials:
            fire("reset")
            if inv:
                fire("read")
            cur = fire(n, w, mask)
            clocks = list(struct.iter_unpack("<QQ", m.device_read(out + 256, 16 * w)))
            assert all(e > s for s, e in clocks)
            clocks = [
                pair for i, pair in enumerate(clocks) if mask & (1 << i)
            ] or clocks
            skew = max(s for s, e in clocks) - min(s for s, e in clocks)
            overlap = min(e for s, e in clocks) - max(s for s, e in clocks)
            nxt = fire("read")
            results.append((w, mask, n, inv, cur, nxt, skew, overlap))
    finally:
        for ptr in (out, data):
            m.devmem_free(ptr)
    return results


def save(arch, results):
    with (HERE / f"fanout_{arch}.csv").open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            ["warps", "mask", "n", "invert", "current", "next", "skew", "overlap"]
        )
        w.writerows(results)


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent.parent / "assembler"))
    save("sm120", measure(build("sm120")))
