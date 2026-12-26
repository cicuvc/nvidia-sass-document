#!/usr/bin/env python3
"""sm_120 constant cache timing. One CTA, private data, cycles including clock edges."""
import argparse
import csv
import random
import struct
import sys

from probe_ldc_cx import CudaModule, assemble, descriptor
from probe_ldc_live import module_global

PATHS = ("B", "BU", "X", "XU")  # CB3, CX. U means LDCU. A aliases X through base+64.
DATA = struct.pack("<1024I", *(0xabc00000 + i for i in range(1024)))
PAD = ["NOP;[7:7:{}:8:0]"] * 32
SYNC = "BAR.SYNC 0;[7:7:{}:6:0]"
START = "CS2R {R8,R9}, SR_CLOCKLO;[7:7:{}:5:0]"
HEAD = """#fn bench(out<8>, handle<8>, alias<8>) {
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:1]
    LDCU.64 {UR6,UR7}, #param(handle);[1:7:{}:1:1]
    LDCU.64 {UR8,UR9}, #param(alias);[4:7:{}:1:1]
    LDC.64 {R6,R7}, #param(out);[2:7:{}:1:1]
    S2R R4, SR_TID.X;[3:7:{}:5:1]
    UMOV UR12, UR6;[7:7:{0,1,4}:8:1]
    UMOV UR12, UR8;[7:7:{}:8:1]
    MOV R0, RZ;[7:7:{2,3}:8:1]
    SHF.R.U32.HI R5, RZ, 0x5, R4;[7:7:{}:6:1]
    LOP3.LUT R4, R4, 0x1f, RZ, 0xc0, !PT;[7:7:{}:6:1]
"""
LOOP = """#def_label(loop)
    IMAD R1, R0, 32, R4;[7:7:{}:6:1]
    IMAD.WIDE.U32 {R2,R3}, R1, 0x10, {R6,R7};[7:7:{}:8:1]
"""


def tail(n):
    return f"""
    IADD3 R0, R0, 0x1, RZ;[7:7:{{}}:6:1]
    ISETP.LT.U32.AND P0, PT, R0, {n}, PT;[7:7:{{}}:13:1]
    @P0 BRA #label(loop);[7:7:{{}}:6:0]
    EXIT;[7:7:{{}}:5:0]
}}"""


def invalidate(mode):
    return [f"CCTL.{c}.IVALL;[7:7:{{}}:5:1]" for c in mode] + PAD


def load(path, offset, dst=16, idx="Z", sb=0, wait="", cx=6):
    prefix = "UR" if path.endswith("U") else "R"
    op = "LDCU" if prefix == "UR" else "LDC"
    bank = {"B": "0x3", "X": f"UR{cx}", "A": "UR8"}[path[0]]
    if path.startswith("A"):
        offset -= 64
    return (f"{op} {prefix}{dst}, c[{bank}][{prefix}{idx}+{offset:#x}];"
            f"[{sb}:7:{{{wait}}}:1:1]")


def finish(path, sb=0):
    lines = [f"CS2R {{R10,R11}}, SR_CLOCKLO;[7:7:{{{sb}}}:8:0]"]
    if path.endswith("U"):
        lines += ["UMOV UR12, UR16;[7:7:{}:8:1]",
                  "IADD3 R11, PT, PT, RZ, UR16, RZ;[7:7:{}:8:1]"]
    else:
        lines.append("MOV R11, R16;[7:7:{}:8:1]")
    return lines + ["STG.E.128 desc[{UR4,UR5}][{R2,R3}], {R8,R9,R10,R11};[7:5:{}:6:0]",
                    "NOP;[7:7:{5}:6:0]"]


def only(warp, label, lines):
    return [f"ISETP.EQ.AND P1, PT, R5, {warp}, PT;[7:7:{{}}:13:1]",
            f"@!P1 BRA #label({label});[7:7:{{}}:6:1]",
            *lines, f"#def_label({label})", SYNC]


def single_source(prime, probe, a, b, inv, reader, invalidator, n):
    lines = [LOOP, *invalidate("CU"), SYNC]
    warm = [load(prime, a, 18), "NOP;[7:7:{0}:8:1]"] if prime else []
    lines += only(0, "primed", warm or ["NOP;[7:7:{}:8:1]"])
    lines += only(invalidator, "invalidated", invalidate(inv))
    lines += only(reader, "measured", [START, load(probe, b), *finish(probe)])
    return HEAD + "\n".join(lines) + tail(n)


def measure(mod, args, warps, n, warm, expected, loads=1):
    size = n * 32 * 16
    out = mod.devmem_alloc(size)
    try:
        mod.device_write(out, bytes(size))
        mod.launch("bench", grid=(1,), block=(32 * warps,), args=[out, *args])
        mod.synchronize()
        raw = mod.device_read(out, size)
    finally:
        mod.devmem_free(out)
    samples = []
    for t, (start, _, end, value) in enumerate(struct.iter_unpack("<4I", raw)):
        i, lane = divmod(t, 32)
        if value != expected[i] or start == end:
            raise AssertionError((i, lane, start, end, value, expected[i]))
        if i >= warm and lane == 0:
            samples.append(((end - start) & 0xffffffff) / loads)
    return sorted(samples)


def single(prime, probe, samples, a=0, b=0, inv="", reader=0, invalidator=0, warps=1):
    n = samples + 8
    a += 1024
    b += 1024
    src = single_source(prime, probe, a, b, inv, reader, invalidator, n)
    mod = CudaModule(assemble(src, arch="sm120", strict_deps=True, user_constants={"data": DATA}))
    ptr, size = module_global(mod, "data")
    if ptr % 256 or size != len(DATA):
        raise ValueError((ptr % 256, size))
    args = [descriptor(ptr, size), descriptor(ptr + 64, size - 64)]
    expected = struct.unpack_from("<I", DATA, b)[0]
    return measure(mod, args, warps, n, 8, [expected] * n)


STEPS = 128
RING_SIZE = 65536
VIEWS = 8


def ring_source(path, n, views, loop_kib=None):
    # Carry the last offset to the next window. Each load waits on its predecessor.
    head = HEAD
    if views > 1:
        params = ", ".join(f"v{i}<8>" for i in range(views))
        head = head.replace(") {", ", " + params + ") {", 1)
        for i in range(views):
            reg = 20 + i * 2
            head += (f"LDCU.64 {{UR{reg},UR{reg+1}}}, #param(v{i});[0:7:{{}}:1:1]\n"
                     f"UMOV UR12, UR{reg};[7:7:{{0}}:8:1]\n")
    lines = [head, *invalidate("CU"), "UMOV UR16, 4;[7:7:{}:8:1]",
             "MOV R16, 4;[7:7:{}:8:1]", LOOP, START]
    for i in range(STEPS):
        cx = 6 if views == 1 else 20 + 2 * (i % views)
        lines.append(load(path, 0, 17-i%2, 16+i%2, i%2, str(1-i%2) if i else "", cx))
    if loop_kib is not None:
        # LOOP address calculation, start clock, chain, output, loop-control tail.
        fixed = 2 + 1 + STEPS + len(finish(path, 1)) + 3
        pad = 64*loop_kib - fixed
        if pad < 0:
            raise ValueError("loop too small")
        lines.insert(lines.index(START), "NOP;[7:7:{}:1:1]\n" * pad)
    return "\n".join([*lines, *finish(path, 1), tail(n)])


def rings(path, samples, configs, views=1, loop_kib=None):
    # A wide ring rotates through descriptors in a fixed order. Shuffle offsets
    # independently within each view, keeping all dependent indices below 64 KiB.
    warm = 64 if views > 1 else 16
    n = samples + warm
    constants = {"data": bytes(RING_SIZE)} if views == 1 else {}
    options = {"user_constants": constants} if constants else {}
    mod = CudaModule(assemble(ring_source(path, n, views, loop_kib), arch="sm120", strict_deps=True, **options))
    if views == 1:
        ptr, size = module_global(mod, "data")
    else:
        size = RING_SIZE * views
        ptr = mod.devmem_alloc(size)
    try:
        if ptr % 256 or size != RING_SIZE * views:
            raise ValueError((ptr % 256, size))
        args = [descriptor(ptr, RING_SIZE), descriptor(ptr + 64, RING_SIZE - 64)]
        if views > 1:
            args.extend(descriptor(ptr + i * RING_SIZE, RING_SIZE) for i in range(views))
        for nodes, stride, seed in configs:
            if nodes % views or nodes * stride > size or stride < 8 or stride % 4:
                raise ValueError((nodes, stride))
            rng = random.Random(seed)
            order = []
            for _ in range(views):
                offsets = [i * stride + 4 for i in range(nodes // views)]
                rng.shuffle(offsets)
                order.append(offsets)
            chain = [x for row in zip(*order) for x in row]
            data = bytearray(size)
            for j, offset in enumerate(chain):
                struct.pack_into("<I", data, (j % views) * RING_SIZE + offset, chain[(j+1) % nodes])
            mod.device_write(ptr, bytes(data))
            root = order[0].index(4) * views
            expected = [chain[(root + (i+1) * STEPS) % nodes] for i in range(n)]
            yield (nodes, stride, seed), measure(mod, args, 1, n, warm, expected, STEPS)
    finally:
        if views > 1:
            mod.devmem_free(ptr)


def configs(seed):
    for stride in (64, 128, 192, 256, 512, 576, 1024, 2048, 4096, 8192):
        for nodes in (4, 5, 8, 9, 12, 16, 17, 20, 24, 32, 33, 40, 48, 64, 65, 72,
                      80, 96, 128, 192, 256, 512, 1024):
            if nodes * stride <= RING_SIZE:
                yield nodes, stride, seed


def wide_configs(seed):
    for nodes in (64, 128, 192, 224, 248, 256, 264, 288, 320, 384, 448, 504, 512, 520,
                  544, 576, 640, 768, 896, 1024, 1152, 1280, 1536, 1792, 2048):
        yield nodes, 256, seed
    for stride in (64, 128):
        for blocks in (448, 504, 512, 520, 544, 640, 768, 896, 1024):
            yield blocks * (256 // stride), stride, seed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=41)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cases", nargs="+", choices=("paths", "spatial", "warps", "ring", "wide"),
                        default=("paths", "spatial", "warps", "ring", "wide"))
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("need positive sample count")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("case prime probe a b inv reader invalidator warps nodes stride seed n p10 p50 p90".split())

    def emit(meta, times):
        writer.writerow([*meta, len(times), *(round(times[int(q*(len(times)-1))], 3)
                                               for q in (.1, .5, .9))])
        sys.stdout.flush()

    def run(case, prime, probe, a=0, b=0, inv="", reader=0, invalidator=0, warps=1):
        emit([case, prime, probe, a, b, inv, reader, invalidator, warps, "", "", ""],
             single(prime, probe, args.samples, a, b, inv, reader, invalidator, warps))

    if "paths" in args.cases:
        for p in PATHS:
            for warm in ("", *PATHS, "A", "AU"):
                run("paths", warm, p)
            for inv in ("C", "U", "CU"):
                run("paths", p, p, inv=inv)
    if "spatial" in args.cases:
        for p in PATHS:
            for a in (0, 124, 252):
                for b in (-4, 0, 4, 16, 28, 32, 60, 64, 92, 96, 124, 128, 188, 192, 252, 256):
                    run("spatial", p, p, a, b)
    if "warps" in args.cases:
        for p in ("X", "XU"):
            for w in range(8):
                for warm in ("", p):
                    run("warps", warm, p, reader=w, warps=8)
                run("warps", p, p, inv="C", invalidator=w, warps=8)
    if "ring" in args.cases:
        for p in PATHS:
            for config, times in rings(p, args.samples, configs(args.seed)):
                emit(["ring", "", p, "", "", "", 0, "", 1, *config], times)

    if "wide" in args.cases:
        for p in ("X", "XU"):
            for config, times in rings(p, args.samples, wide_configs(args.seed), VIEWS):
                emit(["wide", "", p, "", "", "", 0, "", 1, *config], times)


if __name__ == "__main__":
    main()
