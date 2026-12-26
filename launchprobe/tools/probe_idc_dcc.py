#!/usr/bin/env python3
"""GB202 concurrent IDC and DCC: separate warp groups in one CTA, distinct CX regions."""
import argparse
import csv
import random
import statistics
import struct
import sys
from functools import lru_cache

from probe_constant_cache import HEAD, START, SYNC, CudaModule, assemble, descriptor, load, tail

REGION = 16384
WARM = 16
SAMPLES = 41


def body(uniform, kind, n, div):
    path, cx = ("XU", 8) if uniform else ("X", 6)
    lines = []
    if kind == "ring":
        for i in range(n):
            lines.append(load(path, 0, 17-i%2, 16+i%2, i%2, str(1-i%2) if i else "", cx))
        last, req = 16, "1"
    elif kind == "idle":
        lines.append("MOV R16, RZ;[7:7:{}:6:1]")
        last, req = 16, ""
    else:
        for i in range(n):
            sb = (i % 12) // 2
            req = str(sb) if i >= 12 and i % 2 == 0 else ""
            idx = 13 if not uniform and div else "Z"
            last = 16 + i % 12
            lines.append(load(path, (i % 4)*16, last, idx, sb, req, cx))
        req = "0,1,2,3,4,5"
    lines.append(f"CS2R {{R10,R11}}, SR_CLOCKLO;[7:7:{{{req}}}:8:0]")
    if uniform:
        lines += [f"UMOV UR12, UR{last};[7:7:{{}}:8:1]",
                  f"IADD3 R11, PT, PT, RZ, UR{last}, RZ;[7:7:{{}}:8:1]"]
    else:
        lines.append(f"MOV R11, R{last};[7:7:{{}}:8:1]")
    return lines


@lru_cache(None)
def module(ni, nd, ki, kd, li, ld, div):
    # R4 is lane id after HEAD. R5 is the warp number. Both groups start
    # at the same barrier and clock instruction, before the uniform branch.
    lines = [HEAD, "IMAD R12, R5, 32, R4;[7:7:{}:6:1]",
             f"LOP3.LUT R13, R4, {max(1,div)-1}, RZ, 0xc0, !PT;[7:7:{{}}:6:1]",
             "IMAD R13, R13, 4, RZ;[7:7:{}:6:1]",
             "UMOV UR16, 4;[7:7:{}:8:1]", "MOV R16, 4;[7:7:{}:8:1]",
             f"ISETP.LT.U32.AND P1, PT, R5, {ni}, PT;[7:7:{{}}:13:1]",
             "#def_label(loop)",
             f"IMAD R1, R0, {32*(ni+nd)}, R12;[7:7:{{}}:6:1]",
             "IMAD.WIDE.U32 {R2,R3}, R1, 0x10, {R6,R7};[7:7:{}:8:1]",
             SYNC, START, "@!P1 BRA #label(dcc);[7:7:{}:6:1]",
             *body(False, ki, li, div), "BRA #label(store);[7:7:{}:6:1]",
             "#def_label(dcc)", *body(True, kd, ld, div), "#def_label(store)",
             "STG.E.128 desc[{UR4,UR5}][{R2,R3}], {R8,R9,R10,R11};[7:5:{}:6:0]",
             "NOP;[7:7:{5}:6:0]", tail(WARM+SAMPLES)]
    return CudaModule(assemble("\n".join(lines), arch="sm120", strict_deps=True))


def payload(kind, nodes, seed, n, div):
    if kind == "idle":
        return bytes(REGION), [[0]*32]*(WARM+SAMPLES)
    if kind == "stream":
        tag = 0xa0000000 + (seed & 0xfff)*0x10000
        data = struct.pack("<4096I", *(tag+i for i in range(REGION//4)))
        row = [tag + (n-1)%4 * 4 + lane%max(1,div) for lane in range(32)]
        return data, [row]*(WARM+SAMPLES)
    seq = [4+i*64 for i in range(nodes)]
    random.Random(seed).shuffle(seq)
    data = bytearray(REGION)
    for i, pos in enumerate(seq):
        struct.pack_into("<I", data, pos, seq[(i+1)%nodes])
    root = seq.index(4)
    expected = [[seq[(root+(k+1)*n)%nodes]]*32 for k in range(WARM+SAMPLES)]
    return bytes(data), expected


def run(ni, nd, ki, kd, li, ld, div=0, nodes_i=0, nodes_d=0, seed=42):
    mod = module(ni, nd, ki, kd, li, ld, div)
    x, ex = payload(ki, nodes_i, seed, li, div)
    u, eu = payload(kd, nodes_d, seed+1, ld, 0)
    threads = 32*(ni+nd)
    size = (WARM+SAMPLES)*threads*16
    ptr, out = mod.devmem_alloc(2*REGION), mod.devmem_alloc(size)
    try:
        mod.device_write(ptr, x + u)
        mod.device_write(out, bytes(size))
        mod.launch("bench", grid=(1,), block=(threads,),
                   args=[out, descriptor(ptr, REGION), descriptor(ptr+REGION, REGION)])
        mod.synchronize()
        raw = mod.device_read(out, size)
    finally:
        mod.devmem_free(out)
        mod.devmem_free(ptr)
    stats = []
    for k in range(WARM+SAMPLES):
        spans = [[], []]
        origin = struct.unpack_from("<I", raw, k*threads*16)[0]
        for t in range(threads):
            a, _, b, value = struct.unpack_from("<4I", raw, (k*threads+t)*16)
            group = int(t >= ni*32)
            expected = (eu if group else ex)[k][t%32]
            if value != expected or a == b:
                raise AssertionError((k, t, value, expected, a, b))
            if t%32 == 0:
                start = ((a-origin+2**31)%2**32)-2**31
                spans[group].append((start, start+((b-a)&0xffffffff)))
        if k < WARM:
            continue
        intervals = [(min(a for a,b in xs), max(b for a,b in xs)) if xs else (0,0)
                     for xs in spans]
        (a,b),(c,d) = intervals
        total = max(b,d)-min(a,c)
        overlap = max(0,min(b,d)-max(a,c))
        stats.append((b-a,d-c,total,overlap/max(1,d-c)))
    return [statistics.median(col) for col in zip(*stats)]


def experiments():
    for ni,nd in ((4,0),(0,4),(0,8),(4,4),(4,8),(8,16)):
        yield "throughput", ni,nd,"stream","stream",0,0,0
    for ki in ("idle","stream"):
        for div in ((0,) if ki=="idle" else (0,1,4,32)):
            for ni,nd in ((1,1),(4,4)):
                for kd in ("ring","stream"):
                    yield "interference",ni,nd,ki,kd,div,0,31 if kd=="ring" else 0
    for i,d in ((32,0),(0,64),(24,48),(32,64),(33,64),(32,65),(64,64),
                (32,128),(64,128),(128,64),(32,192)):
        yield "capacity",int(i>0),int(d>0),"ring","ring",0,i or 32,d or 64


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("case i_warps d_warps i_kind d_kind i_addresses i_lines d_lines "
                    "i_cyc_per_inst d_cyc_per_inst combined_inst_per_cyc d_overlap".split())
    for case,ni,nd,ki,kd,div,i,d in experiments():
        times = [run(ni, nd, ki, kd, n, n, div, i, d, args.seed) for n in (48,192)]
        ti, td, total = [(y-x)/144 for x, y in zip(times[0][:3], times[1][:3])]
        writer.writerow([case,ni,nd,ki,kd,(div or "imm") if ni and ki=="stream" else "",
                         i if ni else 0, d if nd else 0,
                         round(ti/ni,4) if ni and ki!="idle" else "",
                         round(td/nd,4) if nd else "",
                         round(((ni if ki!="idle" else 0)+nd)/total,4),
                         round(times[1][-1],4) if ni and nd and ki!="idle" else ""])
        sys.stdout.flush()


if __name__ == "__main__":
    main()
