#!/usr/bin/env python3
"""Measure simultaneous disjoint CX rings on selected SM pairs of a GB202."""
import argparse
import csv
import random
import statistics
import struct
import sys

from probe_cmem_scope import SMS, ORDER, topology, relation, barrier, check_device
from assembler.runner import _cuda, _check
from probe_constant_cache import CudaModule, assemble, descriptor, load, START, PAD, STEPS, RING_SIZE

WARM = 16
N = WARM + 41


def source(path, count):
    # Two views per participant. The CTA on the first SM uses a0/a1.
    body = [f"""#fn rings(ctrl<8>, out<8>, a0<8>, a1<8>, b0<8>, b1<8>, first<4>, second<4>) {{
    #pragma SHARED(0x10000)
    LDCU.64 {{UR4,UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:1]
    LDC.64 {{R4,R5}}, #param(ctrl);[1:7:{{}}:1:1]
    LDC.64 {{R6,R7}}, #param(out);[2:7:{{}}:1:1]
    LDC R18, #param(first);[3:7:{{}}:1:1]
    LDC R19, #param(second);[4:7:{{}}:1:1]
    S2R R20, SR_VIRTUALSMID;[5:7:{{}}:6:1]
    MOV R0, RZ;[7:7:{{0,1,2,3,4,5}}:6:1]
    MOV R12, 1;[7:7:{{}}:6:1]
    ISETP.EQ.AND P0, PT, R20, R18, PT;[7:7:{{}}:13:1]
    @P0 BRA #label(firstsm);[7:7:{{}}:6:1]
    ISETP.NE.AND P0, PT, R20, R19, PT;[7:7:{{}}:13:1]
    @P0 EXIT;[7:7:{{}}:6:1]
    MOV R1, {N};[7:7:{{}}:6:1]
    LDCU.64 {{UR20,UR21}}, #param(b0);[0:7:{{}}:1:1]
    LDCU.64 {{UR22,UR23}}, #param(b1);[1:7:{{}}:1:1]
    BRA #label(start);[7:7:{{0,1}}:6:1]
#def_label(firstsm)
    MOV R1, RZ;[7:7:{{}}:6:1]
    LDCU.64 {{UR20,UR21}}, #param(a0);[0:7:{{}}:1:1]
    LDCU.64 {{UR22,UR23}}, #param(a1);[1:7:{{}}:1:1]
    NOP;[7:7:{{0,1}}:8:1]
#def_label(start)
    UMOV UR12, UR20;[7:7:{{}}:8:1]
    UMOV UR12, UR22;[7:7:{{}}:8:1]
    MOV R16, 4;[7:7:{{}}:8:1]
    UMOV UR16, 4;[7:7:{{}}:8:1]
    CCTL.C.IVALL;[7:7:{{}}:5:1]
""", *PAD, """
#def_label(loop)
    IMAD.WIDE.U32 {R2,R3}, R0, 0x4, {R4,R5};[7:7:{}:8:1]
    IMAD.WIDE.U32 {R24,R25}, R1, 0x10, {R6,R7};[7:7:{}:8:1]
""", barrier(0, count), START]
    for i in range(STEPS):
        body.append(load(path, 0, 17-i%2, 16+i%2, i%2, str(1-i%2) if i else "", 20 + 2*(i%2)))
    body.append("CS2R {R10,R11}, SR_CLOCKLO;[7:7:{1}:8:0]")
    if path.endswith("U"):
        body += ["UMOV UR12, UR16;[7:7:{}:8:1]",
                 "IADD3 R11, PT, PT, RZ, UR16, RZ;[7:7:{}:8:1]"]
    else:
        body.append("MOV R11, R16;[7:7:{}:8:1]")
    body.append(f"""
    S2R R9, SR_VIRTUALSMID;[0:7:{{}}:6:1]
    STG.E.128 desc[{{UR4,UR5}}][{{R24,R25}}], {{R8,R9,R10,R11}};[7:5:{{0}}:8:1]
    IADD3 R0, R0, 1, RZ;[7:7:{{5}}:6:1]
    IADD3 R1, R1, 1, RZ;[7:7:{{}}:6:1]
    ISETP.LT.U32.AND P0, PT, R0, {N}, PT;[7:7:{{}}:13:1]
    @P0 BRA #label(loop);[7:7:{{}}:6:1]
    EXIT;[7:7:{{}}:5:0]
}}""")
    return "\n".join(body)


def build(kib, seed):
    rng = random.Random(seed)
    data = bytearray(4*RING_SIZE)
    expected = []
    for role in range(2):
        halves = [[i*256 + 4 for i in range(kib*2)] for _ in range(2)]
        for seq in halves:
            rng.shuffle(seq)
        ring = [v for pair in zip(*halves) for v in pair]
        root = halves[0].index(4)*2
        for j, offset in enumerate(ring):
            base = (2*role + j%2)*RING_SIZE
            struct.pack_into("<I", data, base + offset, ring[(j+1) % len(ring)])
        expected.extend(ring[(root+(i+1)*STEPS) % len(ring)] for i in range(N))
    return bytes(data), expected


def run(path, order, seed, first):
    peers = [None] + [next(i for i in range(SMS) if relation(order, first, i) == group)
                      for group in ("tpc", "gpc", "remote")]
    mods = {n: CudaModule(assemble(source(path, n), arch="sm120", strict_deps=True)) for n in (1, 2)}
    check_device()
    mod = mods[1]
    ctrl, out, ptr = [mod.devmem_alloc(size) for size in (N*4, N*32, 4*RING_SIZE)]
    try:
        handles = [descriptor(ptr+i*RING_SIZE, RING_SIZE) for i in range(4)]
        for kib in (48, 56, 60, 62, 64, 66, 68, 72, 80, 96, 112, 128):
            data, expected = build(kib, seed)
            mod.device_write(ptr, data)
            for peer in peers:
                sms = [first] if peer is None else [first, peer]
                m = mods[len(sms)]
                mod.device_write(ctrl, bytes(N*4))
                mod.device_write(out, bytes(N*32))
                args = m._kernel_param_array([ctrl, out, *handles, first, sms[-1]])
                _check(_cuda().cuLaunchCooperativeKernel(m.func("rings"), SMS, 1, 1, 1, 1, 1, 0, None, args))
                mod.synchronize()
                raw = mod.device_read(out, len(sms)*N*16)
                cycles = [[] for _ in sms]
                for i, (a, sm, b, value) in enumerate(struct.iter_unpack("<4I", raw)):
                    role, step = divmod(i, N)
                    if sm != sms[role] or value != expected[i] or a == b:
                        raise AssertionError((i, sms, sm, value, expected[i], a, b))
                    if step >= WARM:
                        cycles[role].append(((b-a) & 0xffffffff)/STEPS)
                group = "solo" if peer is None else relation(order, first, peer)
                medians = [round(statistics.median(c), 3) for c in cycles]
                yield [path, group, first, peer, kib, seed, medians[0],
                       medians[1] if peer is not None else ""]
    finally:
        for buf in (ctrl, out, ptr):
            mod.devmem_free(buf)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order", default=ORDER)
    parser.add_argument("--seed", type=int, default=42)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--first", type=int, default=0, choices=range(SMS), metavar="SM")
    group.add_argument("--all-gpcs", action="store_true", help="one primary SM in each GPC")
    args = parser.parse_args()
    order = topology(args.order)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("path relation first second KiB_each seed first_p50 second_p50".split())
    gpcs = [g for g, _ in order]
    primaries = [gpcs.index(g) for g in sorted(set(gpcs))] if args.all_gpcs else [args.first]
    for first in primaries:
        for path in ("X", "XU"):
            writer.writerows(run(path, order, args.seed, first))


if __name__ == "__main__":
    main()
