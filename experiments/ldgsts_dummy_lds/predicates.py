"""Test @P0 with runtime lane masks using the cross-launch timing probe."""

import csv
from collections import Counter, defaultdict
from pathlib import Path
import random
import struct
import sys

HERE = Path(__file__).resolve().parent
MASKS = (
    0,
    0xFFFFFFFF,
    1,
    0x80000000,
    0x0000FFFF,
    0xFFFF0000,
    0x55555555,
    0xAAAAAAAA,
    0x7FFFFFFF,
    0xFFFFFFFE,
    0x01010101,
    0x80000001,
    0xF0F0F0F0,
    0x12345678,
)
OPS = ("LDS", "LDG", "STS", "STG")


def sources(arch):
    from admission import kernel

    seq = "S" + "G" * (5 if arch == "sm120" else 10)
    src = kernel(seq, delay=64).replace("SHARED(4096)", "SHARED(8192)")
    src = src.replace("data<8>)", "data<8>, mask<4>)").replace("P0", "P2")
    # P2 routes warp 0 to the flood. P0 comes solely from the kernel argument.
    src = src.replace(
        "    BAR.SYNC 0;",
        """    LDC R14, #param(mask);[3:7:{}:1:0]
    MOV32I R15, 0x1;[7:7:{}:5:1]
    SHF.L.U32 R15, R15, R27, RZ;[7:7:{}:5:1]
    LOP3.LUT R16, R15, R14, RZ, 0xc0;[7:7:{3}:5:1]
    ISETP.NE.AND P0, PT, R16, RZ, PT;[7:7:{}:13:1]
    BAR.SYNC 0;""",
    )
    marker = "    BRA #label(record)"

    def with_tail(ops):
        body = "".join("    " + op + ";[7:7:{}:1:1]\n" for op in ops)
        return src.replace(marker, body + marker, 1)

    cases = {
        "read": with_tail(["NOP"]),
        "reset": with_tail(["@!PT LDS RZ, [RZ]"] * 2),
    }
    for op in OPS:
        tail = []
        for i in range(4):
            inst = dict(
                LDS=f"LDS R{120 + i}, [RZ]",
                LDG=f"LDG.E.STRONG.GPU R{120 + i}, [{{R10,R11}}]",
                STS="STS [R26+0x1000], R4",
                STG=f"STG.E.STRONG.GPU [{{R12,R13}}+0x{8192 + 512 * i:x}], R4",
            )[op]
            tail.append("@P0 " + inst)
            cases[op + str(i + 1)] = with_tail(tail)
    return cases


def build(arch):
    sys.path.insert(0, str(HERE.parent.parent))
    from assembler import assemble

    return {
        key: assemble(src, arch=arch, strict_deps=True)
        for key, src in sources(arch).items()
    }


def measure(cases):
    from runner import CudaModule

    mods = {key: CudaModule(cubin) for key, cubin in cases.items()}
    m = mods["read"]
    print(m.device_name, flush=True)
    out, data = m.devmem_alloc(64), m.devmem_alloc(65536)
    results = []
    try:
        m.devmem_set(data, 1, 16384)

        def fire(key, mask=0):
            mods[key].launch(
                "shareprobe",
                grid=(1,),
                block=(64,),
                args=[out, data, mask],
                shared_mem=8192,
            )
            m.synchronize()
            a, b, c, d = struct.unpack("<4Q", m.device_read(out, 32))
            assert b > a and d > c
            return d - c

        for key in mods:
            fire(key)
        # Validate the actual lane mask from the STG writes outside timed trials.
        for mask in MASKS:
            m.devmem_set(data + 8192, 0, 1024)
            fire("STG1", mask)
            raw = m.device_read(data + 8192, 4096)
            for lane in range(32):
                (value,) = struct.unpack_from("<I", raw, 128 * lane)
                assert value == (32 + lane if (mask >> lane) & 1 else 0), (
                    hex(mask),
                    lane,
                    value,
                )

        trials = [
            (mask, op, n, invert)
            for mask in MASKS
            for op in OPS
            for n in range(1, 5)
            for invert in (0, 1)
        ] * 8
        random.Random(123).shuffle(trials)
        for mask, op, n, invert in trials:
            fire("reset")
            if invert:
                fire("read")
            t = fire(op + str(n), mask)
            u = fire("read")
            results.append((f"{mask:08x}", op, n, invert, t, u))
    finally:
        m.devmem_free(out)
        m.devmem_free(data)
    return results


def save(arch, results):
    with (HERE / f"predicates_{arch}.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["mask", "op", "n", "invert", "current", "next"])
        out.writerows(results)


def summarize(arch):
    counts = defaultdict(Counter)
    with (HERE / f"predicates_{arch}.csv").open() as f:
        for row in csv.DictReader(f):
            pair = "".join(
                "F" if int(row[k]) < 150 else "L" for k in ("current", "next")
            )
            counts[int(row["mask"], 16), row["op"], int(row["n"])][pair] += 1
    names = {
        frozenset(["FL", "LF"]): "X",
        frozenset(["FF", "LL"]): "K",
        frozenset(["FL", "LL"]): "L",
    }
    for mask in MASKS:
        print(
            arch,
            f"{mask:08x}",
            *[
                "".join(
                    names.get(frozenset(counts[mask, op, n]), "?") for n in range(1, 5)
                )
                for op in OPS
            ],
        )
    return counts


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent.parent / "assembler"))
    if "--summary" not in sys.argv:
        save("sm120", measure(build("sm120")))
    for arch in ("sm120", "sm90"):
        if (HERE / f"predicates_{arch}.csv").exists():
            summarize(arch)
