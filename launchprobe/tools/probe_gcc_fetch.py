#!/usr/bin/env python3
"""Compare linear, ordered-JMP and shuffled-JMP fetches over identical 128 B blocks."""
import argparse
import csv
import random
import statistics
import struct
import sys

from probe_constant_cache import CudaModule, assemble
from assembler import assemble_flat

LAUNCH = """#fn fetch(out<8>, code<8>, laps<4>) {
    #pragma MAXREG_COUNT(32)
    LDC.64 {R2,R3}, #param(out);[0:7:{}:1:1]
    LDC.64 {R26,R27}, #param(code);[1:7:{}:1:1]
    LDC R10, #param(laps);[2:7:{}:1:1]
    MOV R11, RZ;[7:7:{0,1,2}:8:1]
    CS2R {R8,R9}, SR_CLOCKLO;[7:7:{}:5:0]
    CALL.ABS.NOINC {R26,R27};[7:7:{}:8:1]
    EXIT;[7:7:{}:5:0]
}"""
SIZES = (60,96,120,128,144,192,256,512,1024)
MODES = ("linear", "ordered", "random", "random_early")


def encode(src):
    return b"".join(struct.pack("<QQ", *word) for word in assemble_flat(src))


def program(base, kib, mode, seed):
    n = 8*kib
    order = list(range(1,n-1))
    if mode.startswith("random"):
        random.Random(seed).shuffle(order)
    order = [0, *order, n-1]
    # Same 128 B footprint, one counter increment per visited block. Direct
    # JMP uses byte VA/4 in [80:34] || [23:16]. Check against the assembler.
    nop = encode("NOP;[7:7:{}:1:1]")
    inc = encode("IADD3 R11, R11, 1, RZ;[7:7:{}:1:1]")
    jmp = int.from_bytes(encode("JMP 0;[7:7:{}:6:0]"), "little")
    body = bytearray((inc + 7*nop)*n)
    if mode != "linear":
        slot = 1 if mode == "random_early" else 7
        for i,j in zip(order,order[1:]):
            target = base + 128*j
            imm = target >> 2
            word = (jmp | ((imm & 255)<<16) | ((imm>>8)<<34)).to_bytes(16, "little")
            if i in (0,1,n-2) and word != encode(f"JMP {target:#x};[7:7:{{}}:6:0]"):
                raise AssertionError("JMP mismatch")
            start = i*128 + slot*16
            body[start:start+16] = word
    end = encode(f"""IADD3 R11, R11, 1, RZ;[7:7:{{}}:5:1]
    IADD3 R10, R10, -1, RZ;[7:7:{{}}:5:1]
    ISETP.NE.AND P0, PT, R10, RZ, PT;[7:7:{{}}:13:1]
    @P0 JMP {base:#x};[7:7:{{}}:6:0]
    MOV R9, R11;[7:7:{{}}:8:1]
    CS2R {{R10,R11}}, SR_CLOCKLO;[7:7:{{}}:8:0]
    STG.E.128 [{{R2,R3}}], {{R8,R9,R10,R11}};[7:7:{{}}:8:1]
    EXIT;[7:7:{{}}:5:0]""")
    if len(end) != 128 or len(body) != n*128:
        raise AssertionError("unexpected encoding length")
    body[-128:] = end
    return bytes(body)


def sweep(seed, reps, sizes=SIZES):
    mod = CudaModule(assemble(LAUNCH, arch="sm120", strict_deps=True))
    out = mod.devmem_alloc(16)
    slot = 2 << 20
    ptr = mod.devmem_alloc(slot*(1+len(sizes)*len(MODES)))
    base = (ptr+slot-1) & -slot
    try:
        for kib in sizes:
            if not 1 <= kib <= 1024:
                raise ValueError(kib)
            n = 8*kib
            laps = max(16, 65536//n)
            for mode in MODES:
                mod.device_write(base, program(base, kib, mode, seed))
                results = []
                for _ in range(reps):
                    mod.device_write(out, bytes(16))
                    mod.launch("fetch", grid=(1,), block=(1,), args=[out, base, laps])
                    mod.synchronize()
                    a,count,b,_ = struct.unpack("<4I", mod.device_read(out,16))
                    if count != n*laps or a == b:
                        raise AssertionError((mode, kib, count, n*laps, a, b))
                    results.append(((b-a)&0xffffffff)/count)
                yield mode,kib,laps,round(statistics.median(results),3)
                base += slot
    finally:
        mod.devmem_free(ptr)
        mod.devmem_free(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--reps",type=int,default=5)
    args = parser.parse_args()
    if args.reps < 1:
        parser.error("positive repetitions required")
    out = csv.writer(sys.stdout,lineterminator="\n")
    out.writerow("mode KiB laps cycles_per_128B".split())
    for row in sweep(args.seed,args.reps):
        out.writerow(row)
        sys.stdout.flush()
