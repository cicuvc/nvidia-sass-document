"""STS data capture and independent LDGSTS destination check, one warp."""

import csv
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests/asm_construct")]


def source(arch, prefix, op, n, mode):
    from probe_ldgsts_operand_latch import source as base

    src = base(prefix, 0, "saddr")
    # Keep initialization, prefix, and readback of both slots from the original probe.
    head, rest = src.split("    LDGSTS.E.32 [R30],")
    tail = rest[rest.index("    LDGDEPBAR;") :]
    head = head.replace(
        "    BAR.SYNC 0;",
        """    MOV32I R16, 0x11223344;[7:7:{3}:5:1]
    BAR.SYNC 0;""",
    )
    body = ["    STS [R30], R16;[7:7:{}:1:1]"]
    for i in range(n):
        inst = dict(
            D="@!PT LDS RZ, [RZ]",
            H=f"SHFL.BFLY PT, R{50 + i}, RZ, 0x1, 0x1f",
            S=f"LDS R{50 + i}, [RZ]",
            T=f"STG.E.STRONG.GPU [{{R8,R9}}+0x{0x10000 + 512 * i:x}], R32",
            N="NOP",
        )[op]
        body.append("    " + inst + ";[7:7:{}:1:1]")
    copy = "    LDGSTS.E.32 [R30+0x400], desc[{UR4,UR5}][{R20,R21}];[7:7:{}:1:1]"
    overwrite = "    MOV32I R16, 0x55667788;[7:7:{}:1:1]"
    if mode == "before":
        body += [overwrite, copy]
    elif mode == "after":
        body += [copy, overwrite]
    else:
        body += [copy]
    src = head + "\n".join(body) + "\n" + tail
    if arch == "sm90":
        src = src.replace("LDCU.64", "ULDC.64")
    return src


def build(arch):
    from assembler import assemble

    cases = {}
    for p in (0, 2, 4, 8):
        for mode in ("before", "after", "control"):
            for op in "DHSTN":
                for n in range(9):
                    key = p, mode, op, n
                    cases[key] = assemble(
                        source(arch, p, op, n, mode), arch=arch, check_deps=False
                    )
    return cases


def measure(cases):
    from runner import CudaModule

    results = {}
    for key, cubin in cases.items():
        m = CudaModule(cubin)
        if not results:
            print(m.device_name, flush=True)
        out, target, flood = (m.devmem_alloc(size) for size in (256, 128, 1 << 17))
        try:
            m.devmem_set(target, 0xABCDEF01, 32)
            counts = [0, 0, 0, 0]
            for rep in range(10):
                m.devmem_set(out, 0, 64)
                m.launch(
                    "ldgstslatch",
                    grid=(1,),
                    block=(32,),
                    args=[out, target, flood],
                    shared_mem=8192,
                )
                m.synchronize()
                if rep:
                    for a, b in struct.iter_unpack("<II", m.device_read(out, 256)):
                        counts[
                            0 if a == 0x11223344 else 1 if a == 0x55667788 else 2
                        ] += 1
                        counts[3] += b != 0xABCDEF01
            results[key] = counts
        finally:
            for ptr in (out, target, flood):
                m.devmem_free(ptr)
    return results


def save(arch, results):
    with (HERE / f"latch_{arch}.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            [
                "wide_prefix",
                "overwrite",
                "filler",
                "n",
                "old",
                "new",
                "other",
                "bad_copy",
            ]
        )
        for key, counts in results.items():
            out.writerow([*key, *counts])


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "assembler"))
    save("sm120", measure(build("sm120")))
