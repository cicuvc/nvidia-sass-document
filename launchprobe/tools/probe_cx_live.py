#!/usr/bin/env python3
"""Check live host updates across two CX views in the same CUDA allocation."""
import argparse
import csv
from functools import lru_cache
import struct
import sys

from probe_ldc_cx import CudaModule, assemble, descriptor
from probe_ldc_live import INITIAL, VALIDATE, classify, exchange


def read(op, handle, offset):
    if op == "LDC":
        return f"""    LDC.64 {{R8,R9}}, c[UR{handle}][RZ+{offset:#x}];[3:7:{{}}:1:1]
    LDC.64 {{R10,R11}}, c[UR{handle}][RZ+{offset+8:#x}];[4:7:{{}}:1:1]
    NOP;[7:7:{{3,4}}:8:1]"""
    lines = [f"    LDCU.128 {{UR16,UR17,UR18,UR19}}, c[UR{handle}][URZ+{offset:#x}];[3:7:{{}}:1:1]"]
    for i in range(4):
        wait = "3" if i == 0 else ""
        lines.append(f"    UMOV UR12, UR{16+i};[7:7:{{{wait}}}:8:1]")
    for i in range(4):
        lines.append(f"    IADD3 R{8+i}, PT, PT, RZ, UR{16+i}, RZ;[7:7:{{}}:8:1]")
    return "\n".join(lines)


def source(prime, probe, mode, a, b, helper=0):
    delay = "    NOP;[7:7:{}:8:0]\n" * 32
    before = ""
    between = VALIDATE[mode] + delay
    if helper:
        # Only thread zero runs the handshake and reads CX. Designate exactly
        # one other thread to issue CCTL after go and before the second load.
        before = """    S2R R20, SR_TID.X;[0:7:{}:5:1]
    ISETP.EQ.AND P0, PT, R20, RZ, PT;[7:7:{0}:13:1]
    @!P0 BRA #label(published);[7:7:{}:6:1]
"""
        between = f"""#def_label(published)
    BAR.SYNC 0;[7:7:{{}}:6:0]
    ISETP.EQ.AND P0, PT, R20, {helper*32}, PT;[7:7:{{}}:13:1]
    @!P0 BRA #label(resume);[7:7:{{}}:6:1]
{between}#def_label(resume)
    BAR.SYNC 0;[7:7:{{}}:6:0]
    ISETP.NE.AND P0, PT, R20, RZ, PT;[7:7:{{}}:13:1]
    @P0 EXIT;[7:7:{{}}:6:1]
"""
    return f"""#fn probe(out<8>, ctl<8>, first<8>, second<8>) {{
    LDCU.64 {{UR4,UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:1]
    LDC.64 {{R6,R7}}, #param(out);[1:7:{{}}:1:1]
    LDC.64 {{R2,R3}}, #param(ctl);[2:7:{{}}:1:1]
    LDCU.64 {{UR6,UR7}}, #param(first);[3:7:{{}}:1:1]
    LDCU.64 {{UR8,UR9}}, #param(second);[4:7:{{}}:1:1]
    UMOV UR12, UR6;[7:7:{{0,1,2,3,4}}:8:1]
    UMOV UR12, UR8;[7:7:{{}}:8:1]
{before}{read(prime, 6, a)}
    STG.E.128.STRONG.GPU desc[{{UR4,UR5}}][{{R6,R7}}], {{R8,R9,R10,R11}};[7:5:{{}}:8:0]
    MOV R12, 1;[7:7:{{5}}:5:1]
    STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R2,R3}}], R12;[7:7:{{}}:8:0]
#def_label(wait_go)
    LDG.E.STRONG.GPU R12, desc[{{UR4,UR5}}][{{R2,R3}}+0x4];[5:7:{{}}:8:0]
    ISETP.EQ.AND P0, PT, R12, RZ, PT;[7:7:{{5}}:13:1]
    @P0 BRA #label(wait_go);[7:7:{{}}:6:1]
{between}{read(probe, 8, b)}
    STG.E.128.STRONG.GPU desc[{{UR4,UR5}}][{{R6,R7}}+0x10], {{R8,R9,R10,R11}};[7:5:{{}}:8:0]
    MOV R12, 1;[7:7:{{5}}:5:1]
    STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R2,R3}}+0x8], R12;[7:7:{{}}:8:0]
    EXIT;[7:7:{{}}:5:0]
}}"""


@lru_cache(None)
def module(prime, probe, mode, a, b, helper):
    return CudaModule(assemble(source(prime, probe, mode, a, b, helper), arch="sm120", strict_deps=True))


def run(prime, probe, mode, a, b, view, timeout, helper):
    # A view specifies (base, length) separately for the first and second read.
    va, vb = view
    offsets = (a - va[0], b - vb[0])
    for (base, length), offset in zip(view, offsets):
        if not (0 <= offset <= length - 16 and 0 <= base <= 512 - length):
            raise ValueError((view, a, b))
    mod = module(prime, probe, mode, *offsets, helper)
    ptr = mod.devmem_alloc(512)
    try:
        if ptr % 256:
            raise ValueError("need 256 B alignment")
        data = bytearray(512)
        first = INITIAL if a == b else tuple(v ^ 0x55555555 for v in INITIAL)
        struct.pack_into("<4I", data, a, *first)
        struct.pack_into("<4I", data, b, *INITIAL)
        mod.device_write(ptr, bytes(data))
        args = [descriptor(ptr + base, length) for base, length in view]
        row = exchange(mod, ptr + b, mode, timeout, args, threads=helper * 32 + 1)
        verdict = classify(row, first)
        if verdict not in ("STALE", "FRESH"):
            raise AssertionError((prime, probe, mode, a, b, row))
        return verdict
    finally:
        mod.devmem_free(ptr)


def cases():
    wide = (0, 512)
    for a, b in ((0, 0), (0, 64), (0, 128), (0, 192), (0, 256), (192, 0), (192, 256)):
        for view in ((wide, wide), ((a, 16), (b, 16))):
            yield a, b, view, VALIDATE if a == b else ("none", "c")
    for b in (16, 32, 48):
        yield 0, b, (wide, wide), ("none", "c")
        yield 0, b, ((0, 16), wide), ("none", "c")
        yield 0, b + 64, ((0, 80), wide), ("none",)
    # Hold the target VA fixed and vary one descriptor at a time.
    for length in (64, 80, 128, 144, 192, 208, 256, 512):
        for b in (64, 128, 192):
            yield 0, b, ((0, length), (b, 16)), ("none",)
    for a, b in ((0, 64), (0, 192), (192, 0), (64, 64), (64, 256)):
        yield a, b, ((a, 16), wide), ("none",)
        if a:
            yield a, b, ((a, 512 - a), wide), ("none",)
    yield 64, 64, (wide, (64, 16)), ("none",)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helpers", action="store_true",
                        help="test a separate invalidating warp in the same CTA")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args()
    if args.repeat < 1 or args.timeout <= 0:
        parser.error("need positive repeat and timeout")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("helper", "prime", "probe", "a", "b", "base1", "len1", "base2", "len2",
                     "mode", "stale", "fresh"))
    for helper in ((1, 4) if args.helpers else (0,)):
        for prime in ("LDC", "LDCU"):
            for probe in ("LDC", "LDCU"):
                for a, b, view, modes in cases():
                    if helper and not (view == ((0, 512), (0, 512)) and a == 0 and b in (0, 192)):
                        continue
                    for mode in modes:
                        results = [run(prime, probe, mode, a, b, view, args.timeout, helper)
                                   for _ in range(args.repeat)]
                        writer.writerow((helper, prime, probe, a, b, *view[0], *view[1], mode,
                                         results.count("STALE"), results.count("FRESH")))
                        sys.stdout.flush()


if __name__ == "__main__":
    main()
