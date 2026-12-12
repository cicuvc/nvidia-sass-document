"""Timed mixed bursts. Assemble locally, send only cubins and driver wrapper to Modal."""

import csv
import statistics
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests/asm_construct")]


def source(seq, warps):
    from probe_mio_queue_depth import source as skeleton

    src = skeleton(0, "lsu", tuple(range(warps)), 1)
    ops = []
    for i, op in enumerate(seq):
        addr = f"[{{R30,R31}}+0x{4096 + i * 4096:x}]"
        inst = dict(
            G=f"LDG.E.STRONG.GPU R{40 + i}, {addr}",
            W=f"STG.E.128.STRONG.GPU [{{R28,R29}}+0x{4096 + i * 4096:x}], {{R32,R33,R34,R35}}",
            S=f"LDS R{40 + i}, [RZ]",
            H=f"SHFL.BFLY PT, R{40 + i}, RZ, 0x1, 0x1f",
            D="@!PT LDS RZ, [RZ]",
            N="NOP",
        )[op]
        ops.append("    " + inst + ";[7:7:{}:1:1]")
    # STG.128 has a separate, aligned, initialized data quad and nonoverlapping lanes.
    src = src.replace(
        "    BAR.SYNC",
        "".join(f"    MOV R{r}, R4;[7:7:{{}}:5:1]\n" for r in range(32, 36))
        + "    IMAD.WIDE.U32 {R28,R29}, R4, 0x10, {R2,R3};[7:7:{}:5:1]\n    BAR.SYNC",
    )
    tail = "    CS2R {R22,R23}"
    return src.replace(tail, "\n".join(ops + [tail]))


def series():
    for w in (1, 4):
        for op in ("G", "S", "H", "D", "W", "GS", "SG"):
            for n in range(21):
                yield w, op, n, (op * 21)[:n]
    for k in (3, 6, 10):
        for op in "GSHDN":
            for n in range(13):
                yield 1, f"W{k}_{op}", n, "W" * k + op * n
    for op in "GSHDN":
        for n in range(21):
            yield 1, "G_then_" + op, n, "G" * n + op


def build(arch):
    from assembler import assemble

    cases = {}
    for w, _, _, seq in series():
        if (w, seq) not in cases:
            cases[w, seq] = assemble(source(seq, w), arch=arch)
    return cases


def measure(cases):
    from runner import CudaModule

    results = {}
    for (w, seq), cubin in cases.items():
        mod = CudaModule(cubin)
        if not results:
            print(mod.device_name, flush=True)
        out = mod.devmem_alloc(1 << 18)
        spans = []
        try:
            mod.devmem_set(out, 0, (1 << 18) // 4)
            for _ in range(12):
                mod.launch("mioburst", grid=(1,), block=(32 * w,), args=[out])
                mod.synchronize()
                stamps = list(struct.iter_unpack("<QQ", mod.device_read(out, 16 * w)))
                assert all(0 < a < b for a, b in stamps)
                spans.append(max(b for a, b in stamps) - min(a for a, b in stamps))
        finally:
            mod.devmem_free(out)
        results[w, seq] = spans[1:]
    return results


def save(arch, results):
    with (HERE / f"queues_{arch}.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["warps", "pattern", "n", "sequence", "median", "min", "max"])
        for w, name, n, seq in series():
            vals = results[w, seq]
            out.writerow(
                [w, name, n, seq, statistics.median(vals), min(vals), max(vals)]
            )


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "assembler"))
    save("sm120", measure(build("sm120")))
