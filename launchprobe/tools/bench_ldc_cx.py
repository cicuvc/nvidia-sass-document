#!/usr/bin/env python3
"""Paired bound CB3 / bindless CX load timing, sm_120. Outputs CSV."""
import argparse
import csv
import statistics
import struct
import sys

from probe_ldc_cx import CudaModule, assemble, descriptor
from probe_ldc_live import module_global

# A 31-word cycle of byte offsets. Distinct addresses for the lane sweep.
WORDS = [4 * ((i + 1) % 31) for i in range(31)] + [0x12340000 + i for i in range(31, 64)]
DATA = struct.pack("<64I", *WORDS)
WARM = 8
CASES = ("chain", "serial", "indexed", "stream0", "stream1", "stream4", "stream32",
         "bind64", "bind128")


def reg(prefix, base, width):
    if width == 1:
        return f"{prefix}{base}"
    return "{" + ",".join(f"{prefix}{base+j}" for j in range(width)) + "}"


def block(op, mode, width, n, cx, slot, warps, dense, cb0):
    # Timing ends after all outstanding writes. Store one record per lane.
    u = op == "LDCU"
    p = "UR" if u else "R"
    chase = mode == "chain"
    bind = mode.startswith("bind")
    depth = 12 if mode.startswith("stream") else 1
    div = max(1, int(mode[6:])) if mode.startswith("stream") else 1
    suffix = {1: "", 2: ".64", 4: ".128"}[width]
    lines = [
        f"LOP3.LUT R5, R4, {div-1}, RZ, 0xc0, !PT;[7:7:{{}}:5:1]",
        "IMAD R5, R5, 0x4, RZ;[7:7:{}:6:1]",
        "UMOV UR14, 0x0;[7:7:{}:6:1]",
        f"{'UMOV UR16' if u else 'MOV R16'}, 0x4;[7:7:{{}}:8:1]",
        "BAR.SYNC 0;[7:7:{}:6:0]",
        "CS2R {R8,R9}, SR_CLOCKLO;[7:7:{}:5:0]",
    ]
    bank = ("UR8" if bind else "UR6") if cx else ("0x0" if cb0 else "0x3")
    for i in range(n):
        if chase:
            idx = f"{p}{16+i%2}"
            dst = 17-i%2
        else:
            idx = ("UR14" if u else "R5") if not bind and mode not in ("serial", "stream0") else p+"Z"
            dst = 16 + (i % depth)*width
        offset = 0 if chase else (16 * (i % 4))
        if depth > 1:
            # Six groups of two independent results. Reclaim each group
            # only after the two loads that previously wrote it complete.
            sb = (i % depth) // 2
            req = str(sb) if i >= depth and i % 2 == 0 else ""
        else:
            sb = i % 2
            req = str(1-sb) if i else ""
        if bind:
            # Alternate two views of the same CB3, 64 bytes apart. Compare the
            # direct bound load with descriptor fetch + dependent CX load.
            if not cx:
                offset += (i % 2) * 64
            else:
                if mode == "bind64":
                    name = "other" if i % 2 else "handle"
                    fetch = f"LDCU.64 {{UR8,UR9}}, #param({name})"
                else:
                    fetch = f"LDCU.128 {{UR8,UR9,UR10,UR11}}, c[UR2][UR14+{16*(i%2)}]"
                lines.append(f"{fetch};[5:7:{{{req}}}:1:1]")
                req = "5"
        if cb0 and not cx:
            offset += 0x3a0  # sm_120: 0x380 + four 8-byte parameters
        # Never use 1:0 immediately before waiting on this very load.
        eg = int(not dense or depth == 1 or i == n - 1)
        lines.append(f"{op}{suffix} {reg(p, dst, width)}, c[{bank}][{idx}+{offset:#x}];"
                     f"[{sb}:7:{{{req}}}:1:{eg}]")
    waits = "0,1,2,3,4,5" if depth > 1 else str(sb)
    lines += [f"CS2R {{R10,R11}}, SR_CLOCKLO;[7:7:{{{waits}}}:8:0]"]
    if u:
        lines += [f"UMOV UR12, UR{dst};[7:7:{{}}:8:1]",
                  f"IADD3 R11, PT, PT, RZ, UR{dst}, RZ;[7:7:{{}}:8:1]"]
    else:
        lines.append(f"MOV R11, R{dst};[7:7:{{}}:8:1]")
    lines += [
        f"STG.E.128 desc[{{UR4,UR5}}][{{R2,R3}}+{slot * warps * 512:#x}], "
        "{R8,R9,R10,R11};[7:5:{}:6:0]",
        "NOP;[7:7:{5}:6:0]",
    ]
    return lines


def source(op, mode, width, n, order, warps, samples, dense=False, cb0=False):
    head = """#fn bench(out<8>, handle<8>, other<8>, directory<8>) {
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
    LDCU.64 {UR6,UR7}, #param(handle);[1:7:{}:1:0]
    LDC.64 {R6,R7}, #param(out);[2:7:{}:1:0]
    LDCU.64 {UR2,UR3}, #param(directory);[4:7:{}:1:0]
    LDCU.64 {UR8,UR9}, #param(handle);[5:7:{}:1:0]
    S2R R4, SR_TID.X;[3:7:{}:5:1]
    UMOV UR12, UR6;[7:7:{0,1,4,5}:8:1]
    MOV R0, RZ;[7:7:{2,3}:8:1]
#def_label(loop)
    IMAD R1, R0, STRIDE, R4;[7:7:{}:6:1]
    IMAD.WIDE.U32 {R2,R3}, R1, 0x10, {R6,R7};[7:7:{}:8:1]
""".replace("STRIDE", str(64 * warps))
    if cb0:
        head = head.replace("directory<8>", "directory<8>, data<256>")
    body = []
    for slot in range(2):
        body.extend(block(op, mode, width, n, slot ^ order, slot, warps, dense, cb0))
    tail = """
    IADD3 R0, R0, 0x1, RZ;[7:7:{}:6:1]
    ISETP.LT.U32.AND P0, PT, R0, COUNT, PT;[7:7:{}:13:1]
    @P0 BRA #label(loop);[7:7:{}:6:0]
    EXIT;[7:7:{}:5:0]
}""".replace("COUNT", str(samples + WARM))
    return head + "\n".join(body) + tail


def run(op, mode, width, n, order, warps, samples, dense=False, cb0=False):
    src = source(op, mode, width, n, order, warps, samples, dense, cb0)
    cubin = assemble(src, arch="sm120", strict_deps=True, user_constants={"ring": DATA})
    mod = CudaModule(cubin)
    ptr, length = module_global(mod, "ring")
    if length != len(DATA):
        raise RuntimeError(f"expected {len(DATA)} bytes in CB3, got {length}")
    threads = warps * 32
    size = (samples + WARM) * 2 * threads * 16
    out = mod.devmem_alloc(size)
    mod.device_write(out, bytes(size))
    h0, h1 = descriptor(ptr, length), descriptor(ptr + 64, length - 64)
    directory = mod.devmem_alloc(64)
    mod.device_write(directory, struct.pack("<4Q", h0, h1, h1, h0))
    params = [out, h0, h1, descriptor(directory, 64)]
    if cb0:
        params.append(DATA)
    mod.launch("bench", grid=(1,), block=(threads,), args=params)
    mod.synchronize()
    raw = mod.device_read(out, size)
    mod.devmem_free(out)
    mod.devmem_free(directory)
    pair = [[], []]
    div = max(1, int(mode[6:])) if mode.startswith("stream") else 1
    for i in range(samples + WARM):
        for slot in range(2):
            start, end = [], []
            for t in range(threads):
                pos = ((2*i + slot) * threads + t) * 16
                a, _, b, value = struct.unpack_from("<4I", raw, pos)
                if mode == "chain":
                    expected = 4 * ((1 + n) % 31)
                else:
                    expected = WORDS[4*((n-1) % 4) + (t % div)
                                     + (16*((n-1) % 2) if mode.startswith("bind") else 0)]
                if value != expected:
                    raise AssertionError((op, mode, width, n, order, i, slot, t, value, expected))
                if t % 32 == 0:
                    start.append(a)
                    end.append(b)
            if i >= WARM:
                origin = start[0]

                def relative(x):
                    return ((x-origin+2**31) % 2**32)-2**31

                pair[slot ^ order].append(max(map(relative, end))-min(map(relative, start)))
    return pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=41)
    parser.add_argument("--warps", type=int, default=1)
    parser.add_argument("--cb0", action="store_true", help="compare a CB0 copy to CX targeting CB3")
    parser.add_argument("--dense", action="store_true", help="use 1:0 inside independent streams")
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    args = parser.parse_args()
    if args.warps not in range(1, 17) or args.samples < 1:
        parser.error("need 1-16 warps and a positive sample count")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("bank", "dense", "warps", "op", "bits", "case", "n", "first",
                     "bound_p10", "bound_p50", "bound_p90",
                     "cx_p10", "cx_p50", "cx_p90", "paired_delta_p50"))
    for mode in args.cases:
        for op, widths in (("LDC", (1, 2)), ("LDCU", (1, 2, 4))):
            if mode in ("stream4", "stream32") and op == "LDCU":
                continue
            for width in ((1,) if mode in ("chain", "stream4", "stream32", "bind64", "bind128") else widths):
                for n in (24, 120):
                    for order in (0, 1):
                        a, b = run(op, mode, width, n, order, args.warps,
                                   args.samples, args.dense, args.cb0)
                        stats = [sorted(v)[int(q*(len(v)-1))] for v in (a, b) for q in (.1,.5,.9)]
                        writer.writerow((0 if args.cb0 else 3, int(args.dense), args.warps, op,
                                         width * 32, mode, n, ("bound", "cx")[order], *stats,
                                         statistics.median(y-x for x, y in zip(a, b))))
                        sys.stdout.flush()


if __name__ == "__main__":
    main()
