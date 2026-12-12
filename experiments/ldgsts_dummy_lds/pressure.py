"""Two-SMSP blocked admission. Vary the flood phase and final request."""

from pathlib import Path
import csv
import statistics
import struct
import sys

HERE = Path(__file__).resolve().parent


def build(arch):
    from admission import kernel
    from assembler import assemble

    cases = {}
    for delay in (64, 72, 80, 88):
        for pre in "GS":
            for n in range(2, 12):
                for last in "GSDHN":
                    seq = pre * (n - 1) + last
                    cases[delay, seq] = assemble(
                        kernel(seq, delay=delay), arch=arch, strict_deps=True
                    )
    # Walk a single substitution across the first blocked burst.
    length = 6 if arch == "sm120" else 11
    for delay in (64, 80):
        for a, b in ("SG", "GS", "SD", "SH", "DG", "HG", "GD", "GH"):
            for pos in range(length):
                seq = a * pos + b + a * (length - 1 - pos)
                cases[delay, seq] = assemble(
                    kernel(seq, delay=delay), arch=arch, strict_deps=True
                )
    for n in (length, length + 1, length + 2):
        for k in range(1, n):
            for pos in range(n - k + 1):
                seq = "S" * pos + "G" * k + "S" * (n - k - pos)
                if (64, seq) not in cases:
                    cases[64, seq] = assemble(
                        kernel(seq, delay=64), arch=arch, strict_deps=True
                    )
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
            mod.devmem_set(data, 1, 1024)
            for _ in range(10):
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
    with (HERE / f"pressure_{arch}.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            ["delay", "sequence", "n", "median", "min", "max", "start", "flood"]
        )
        for (delay, seq), vals in results.items():
            t, offset, flood = zip(*vals)
            out.writerow(
                [
                    delay,
                    seq,
                    len(seq),
                    statistics.median(t),
                    min(t),
                    max(t),
                    statistics.median(offset),
                    statistics.median(flood),
                ]
            )


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent.parent / "assembler"))
    save("sm120", measure(build("sm120")))
