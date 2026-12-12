"""Vary counted request types, post-clock instructions, and flood length."""

import csv
from collections import Counter
from pathlib import Path
import statistics
import struct
import sys

HERE = Path(__file__).resolve().parent


def build(arch):
    from admission import kernel
    from assembler import assemble

    length = 6 if arch == "sm120" else 11
    cases = {}
    for variant in (
        "base",
        "H",
        "D",
        "F",
        "L",
        "T",
        "extraS",
        "extraN",
        "priorS",
        "priorD",
        "priorH",
        "priorN",
        "f45",
        "f46",
        "f47",
        "f49",
        "f50",
        "f51",
        "f52",
        "spacing",
    ):
        for k in range(1, length + 1):
            s = variant if variant in ("H", "D") else "S"
            g = variant if variant in ("L", "F") else "G"
            seq = s + g * (length - k) + s * (k - 1)
            prefix = int(variant[1:]) if variant.startswith("f") else 48
            src = kernel(seq, delay=64, prefix=prefix)
            if variant == "T":
                for i in range(1, 1 + length - k):
                    src = src.replace(
                        f"LDG.E.STRONG.GPU R{100 + i}, [{{R10,R11}}]",
                        f"STG.E.STRONG.GPU [{{R12,R13}}+0x{8192 + 512 * i:x}], R4",
                    )
            if variant.startswith("extra"):
                marker = "    BRA #label(record)"
                op = "LDS R120, [RZ]" if variant == "extraS" else "NOP"
                src = src.replace(marker, "    " + op + ";[7:7:{}:1:1]\n" + marker, 1)
            if variant.startswith("prior"):
                op = dict(
                    S="LDS R120, [RZ]",
                    H="SHFL.BFLY PT, R120, RZ, 0x1, 0x1f",
                    D="@!PT LDS RZ, [RZ]",
                    N="NOP",
                )[variant[-1]]
                marker = "    BAR.SYNC 0;"
                src = src.replace(
                    marker,
                    "    " + op + ";[3:7:{}:1:1]\n    NOP;[7:7:{3}:1:1]\n" + marker,
                )
            if variant == "spacing":
                marker = "    CS2R {R20,R21}"
                src = src.replace(marker, "    NOP;[7:7:{}:1:1]\n" * 4 + marker, 1)
            cases[variant, k] = assemble(src, arch=arch, strict_deps=True)
    return cases


def measure(cases):
    from runner import CudaModule

    results = {}
    for key, cubin in cases.items():
        mod = CudaModule(cubin)
        if not results:
            print(mod.device_name, flush=True)
        out = mod.devmem_alloc(32)
        data = mod.devmem_alloc(65536)
        samples = []
        try:
            mod.devmem_set(data, 1, 16384)
            for _ in range(34):
                mod.launch("shareprobe", grid=(1,), block=(64,), args=[out, data])
                mod.synchronize()
                f0, f1, v0, v1 = struct.unpack("<4Q", mod.device_read(out, 32))
                assert f1 > f0 and v1 > v0
                samples.append((v1 - v0, v0 - f0, f1 - f0))
        finally:
            mod.devmem_free(data)
            mod.devmem_free(out)
        results[key] = samples[1:]
    return results


def save(arch, results):
    with (HERE / f"period_{arch}.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            [
                "variant",
                "k",
                "median",
                "min",
                "max",
                "start",
                "flood",
                "under150",
                "histogram",
            ]
        )
        for (v, k), vals in results.items():
            t, offset, flood = zip(*vals)
            out.writerow(
                [
                    v,
                    k,
                    statistics.median(t),
                    min(t),
                    max(t),
                    statistics.median(offset),
                    statistics.median(flood),
                    sum(x < 150 for x in t),
                    sorted(Counter(t).items()),
                ]
            )


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent.parent / "assembler"))
    save("sm120", measure(build("sm120")))
