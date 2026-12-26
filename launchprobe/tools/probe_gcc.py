#!/usr/bin/env python3
"""GB202 GCC paired data accesses. First view length and read spacing are independent."""
import csv
import struct
import sys
from functools import lru_cache

from probe_constant_cache import HEAD, LOOP, START, PAD, CudaModule, assemble, descriptor, load, tail

REPS = 128
DATA = struct.pack("<128I", *(0x53a00000+i for i in range(128)))


def copy(path, dest, src):
    if path == "X":
        return [f"MOV R{dest}, R{src};[7:7:{{}}:8:1]"]
    return [f"UMOV UR12, UR{src};[7:7:{{}}:8:1]",
            f"IADD3 R{dest}, PT, PT, RZ, UR{src}, RZ;[7:7:{{}}:8:1]"]


@lru_cache(None)
def module(first, offset, gap):
    second = "XU" if first == "X" else "X"
    lines = [HEAD, LOOP, "CCTL.C.IVALL;[7:7:{}:5:1]", *PAD]
    if gap == "cold":
        lines.append("MOV R9, RZ;[7:7:{}:5:1]")
    else:
        lines.append(load(first, 0, dst=18, sb=1))
        if gap == "wait":
            lines += ["NOP;[7:7:{1}:8:1]", *PAD]
        else:
            lines += ["NOP;[7:7:{}:8:0]"]*gap
    lines += [START, load(second, offset, cx=8),
              "CS2R {R10,R11}, SR_CLOCKLO;[7:7:{0}:8:0]",
              *copy(second, 11, 16)]
    if gap != "cold":
        lines += ["NOP;[7:7:{1}:8:1]", *copy(first, 9, 18)]
    else:
        lines.append("MOV R9, RZ;[7:7:{}:8:1]")
    lines += ["STG.E.128 desc[{UR4,UR5}][{R2,R3}], {R8,R9,R10,R11};[7:5:{}:6:0]",
              "NOP;[7:7:{5}:6:0]", tail(REPS)]
    return CudaModule(assemble("\n".join(lines), arch="sm120", strict_deps=True))


def run(first, length, offset, gap):
    mod = module(first, offset, gap)
    size = REPS*32*16
    ptr = mod.devmem_alloc(len(DATA))
    out = mod.devmem_alloc(size)
    try:
        if ptr % 256:
            raise ValueError("need 256 B alignment")
        mod.device_write(ptr, DATA)
        mod.device_write(out, bytes(size))
        mod.launch("bench", grid=(1,), block=(32,),
                   args=[out, descriptor(ptr, length), descriptor(ptr, len(DATA))])
        mod.synchronize()
        raw = mod.device_read(out, size)
    finally:
        mod.devmem_free(out)
        mod.devmem_free(ptr)
    times = []
    for t,(a,x,b,y) in enumerate(struct.iter_unpack("<4I", raw)):
        if x != (0 if gap == "cold" else 0x53a00000) or y != 0x53a00000 + offset//4 or a == b:
            raise AssertionError((first, length, offset, gap, t, a, x, b, y))
        if t >= 8*32 and t%32 == 0:
            times.append((b-a)&0xffffffff)
    times.sort()
    return [times[int(q*(len(times)-1))] for q in (.1,.5,.9)]


def cases():
    for path in ("X","XU"):
        for offset in (0,64,256):
            for gap in ("cold",0,4,12,20,28,36,44,52,64,"wait"):
                yield path,512,offset,gap
        for length in (16,64,80,128,144,192,208,256):
            for offset in (64,128,192):
                yield path,length,offset,"wait"
        for offset in (0,16,32,48):
            yield path,16,offset,"wait"
        for offset in (80,96,112):
            yield path,80,offset,"wait"


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("first length offset gap p10 p50 p90".split())
    for case in cases():
        writer.writerow([*case, *run(*case)])
        sys.stdout.flush()
