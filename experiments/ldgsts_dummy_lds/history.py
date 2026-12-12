"""Same timed stream, varying the instructions AFTER the end timestamp."""

import csv
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent


def build(arch):
    from admission import kernel
    from assembler import assemble

    seq = "S" + "G" * (5 if arch == "sm120" else 10)
    cases = {}
    for op in "NSDHTCVMGAPXBZYUQREI":
        for n in range(1, 5):
            src = kernel(seq, delay=64)
            src = src.replace("SHARED(4096)", "SHARED(8192)")
            marker = "    BRA #label(record)"
            extra = []
            for i in range(n):
                inst = dict(
                    N="NOP",
                    S=f"LDS R{120 + i}, [RZ]",
                    D="@!PT LDS RZ, [RZ]",
                    H=f"SHFL.BFLY PT, R{120 + i}, RZ, 0x1, 0x1f",
                    T=f"STG.E.STRONG.GPU [{{R12,R13}}+0x{8192 + 512 * i:x}], R4",
                    C="STS [R26+0x1000], R4",
                    V=f"LDS.128 {{R{120 + 4 * i},R{121 + 4 * i},R{122 + 4 * i},R{123 + 4 * i}}}, [RZ]",
                    M="MEMBAR.ALL.CTA",
                    G=f"LDG.E.STRONG.GPU R{120 + i}, [{{R10,R11}}]",
                    A=f"LDGSTS.E.32 [R26+0x{4096 + 16 * i:x}], [{{R10,R11}}]",
                    P=f"@!PT LDGSTS.E.32 [R26+0x{4096 + 16 * i:x}], [{{R10,R11}}]",
                    B="NOP",
                    Z="@!PT STS [RZ], RZ",
                    Y="@!PT STG.E.STRONG.GPU [{R12,R13}+0x2000], R4",
                    U=f"@!PT SHFL.BFLY PT, R{120 + i}, RZ, 0x1, 0x1f",
                    Q="@!PT LDS RZ, [RZ]",
                    R="@!PT LDS RZ, [RZ]",
                    E="@!PT LDS RZ, [RZ]",
                    I="@!PT LDS RZ, [RZ]",
                    X=f"@!PT LDG.E.STRONG.GPU R{120 + i}, [{{R10,R11}}]",
                )[op]
                extra.append("    " + inst + ";[7:7:{}:1:1]")
            if op in "QR":
                pred = "@!PT " if op == "R" else ""
                extra.append(
                    "    " + pred + "LDGSTS.E.32 [R26+0x1000], [{R10,R11}];[7:7:{}:1:1]"
                )
            if op == "E":
                extra.append("    MEMBAR.ALL.CTA;[7:7:{}:1:1]")
            if op in "APBQR":
                extra.extend(
                    [
                        "    LDGDEPBAR;[0:7:{}:1:0]",
                        "    DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]",
                    ]
                )
            if op == "I":
                extra.insert(
                    0, "    LDGSTS.E.32 [R26+0x1000], [{R10,R11}];[7:7:{}:1:1]"
                )
                extra.extend(
                    [
                        "    LDGDEPBAR;[0:7:{}:1:0]",
                        "    DEPBAR.LE SB0, 0x0;[7:7:{}:5:1]",
                    ]
                )
            src = src.replace(marker, "\n".join(extra + [marker]), 1)
            load = "ULDC" if arch == "sm90" else "LDCU"
            src = src.replace(
                "    BAR.SYNC 0;",
                "    "
                + load
                + """.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[3:7:{}:1:0]
    NOP;[7:7:{3}:1:1]
    BAR.SYNC 0;""",
            )
            src = src.replace("], [{R10,R11}]", "], desc[{UR4,UR5}][{R10,R11}]")
            cases[op + str(n)] = assemble(src, arch=arch, strict_deps=True)
    return cases


def measure(cases):
    from runner import CudaModule

    mods = {key: CudaModule(cubin) for key, cubin in cases.items()}
    m = mods["N1"]
    print(m.device_name, flush=True)
    out, data = m.devmem_alloc(64), m.devmem_alloc(65536)
    results = []
    try:
        m.devmem_set(data, 1, 16384)

        def fire(key):
            mods[key].launch(
                "shareprobe", grid=(1,), block=(64,), args=[out, data], shared_mem=8192
            )
            try:
                m.synchronize()
            except RuntimeError:
                print("failed", key, flush=True)
                raise
            a, b, c, d = struct.unpack("<4Q", m.device_read(out, 32))
            assert b > a and d > c
            return c - a, d - c

        for key in mods:
            fire(key)
        for key in mods:
            for pattern in ("alone", "alternate", "pulse"):
                for i in range(32):
                    which = (
                        key
                        if (
                            pattern == "alone"
                            or (pattern == "alternate" and i % 2 == 0)
                            or (pattern == "pulse" and i % 8 == 0)
                        )
                        else "N1"
                    )
                    results.append((key, pattern, i, which, *fire(which)))
    finally:
        m.devmem_free(out)
        m.devmem_free(data)
    return results


def save(arch, results):
    with (HERE / f"history_{arch}.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["case", "pattern", "i", "launched", "start", "span"])
        out.writerows(results)


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent.parent / "assembler"))
    save("sm120", measure(build("sm120")))
