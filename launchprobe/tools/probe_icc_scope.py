#!/usr/bin/env python3
"""Test ICC sharing with disjoint and identical loops on selected GB202 SMs."""
import argparse
import csv
import statistics
import struct
import sys

from probe_cmem_scope import SMS, ORDER, topology, relation, barrier, check_device, assemble, CudaModule
from assembler.runner import _cuda, _check

ITERS = 256


def loop(label, nops):
    return "\n".join([
        f"#def_label({label})",
        *(["NOP;[7:7:{}:1:1]"] * nops),
        "IADD3 R10, R10, -0x1, RZ;[7:7:{}:5:1]",
        "ISETP.NE.AND P0, PT, R10, RZ, PT;[7:7:{}:13:1]",
        f"@P0 BRA #label({label});[7:7:{{}}:6:0]",
    ])


def source(nops):
    return f"""#fn icc(ctrl<8>, out<8>, first<4>, second<4>, same<4>, count<4>) {{
    #pragma SHARED(0x10000)
    LDCU.64 {{UR4,UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:1]
    LDC.64 {{R2,R3}}, #param(ctrl);[1:7:{{}}:1:1]
    LDC.64 {{R4,R5}}, #param(out);[2:7:{{}}:1:1]
    LDC R18, #param(first);[3:7:{{}}:1:1]
    LDC R19, #param(second);[4:7:{{}}:1:1]
    S2R R20, SR_VIRTUALSMID;[5:7:{{}}:6:1]
    MOV R12, 1;[7:7:{{0,1,2,3,4,5}}:6:1]
    LDC R21, #param(same);[0:7:{{}}:1:1]
    LDC R22, #param(count);[1:7:{{}}:1:1]
    IMAD.WIDE.U32 {{R6,R7}}, R20, 0x10, {{R4,R5}};[7:7:{{0,1}}:8:1]
    MOV R10, {ITERS};[7:7:{{}}:6:1]
    ISETP.EQ.AND P2, PT, R20, R18, PT;[7:7:{{}}:13:1]
    ISETP.NE.AND P0, PT, R20, R19, !P2;[7:7:{{}}:13:1]
    @P0 EXIT;[7:7:{{}}:6:1]
    ISETP.NE.OR P2, PT, R21, RZ, P2;[7:7:{{}}:13:1]
{barrier(0, "R22")}
    CS2R {{R8,R9}}, SR_CLOCKLO;[7:7:{{}}:5:0]
    @P2 BRA #label(left);[7:7:{{}}:6:0]
{loop("right", nops)}
    BRA #label(done);[7:7:{{}}:6:0]
{loop("left", nops)}
#def_label(done)
    CS2R {{R10,R11}}, SR_CLOCKLO;[7:7:{{}}:8:0]
    S2R R9, SR_VIRTUALSMID;[0:7:{{}}:6:1]
    STG.E.128 desc[{{UR4,UR5}}][{{R6,R7}}], {{R8,R9,R10,R11}};[7:7:{{0}}:8:1]
    EXIT;[7:7:{{}}:5:0]
}}"""


def measure(kib, order, first, repeats):
    nops = kib*64 - 3
    mod = CudaModule(assemble(source(nops), arch="sm120", strict_deps=True))
    check_device()
    ctrl = mod.devmem_alloc(16)
    out = mod.devmem_alloc(16*SMS)
    try:
        for group in ("solo", "tpc", "gpc", "remote"):
            peer = first if group == "solo" else next(i for i in range(SMS)
                                                      if relation(order, first, i) == group)
            sms = sorted({first, peer})
            for same in ([True] if peer == first else [True, False]):
                samples = {s: [] for s in sms}
                args = mod._kernel_param_array([ctrl, out, first, peer, int(same), len(sms)])
                for _ in range(repeats):
                    mod.device_write(ctrl, bytes(16))
                    mod.device_write(out, bytes(16*SMS))
                    _check(_cuda().cuLaunchCooperativeKernel(mod.func("icc"), SMS, 1, 1,
                                                            1, 1, 1, 0, None, args))
                    mod.synchronize()
                    raw = mod.device_read(out, 16*SMS)
                    for s in sms:
                        t0, actual, t1, _ = struct.unpack_from("<4I", raw, s*16)
                        if actual != s or t0 == t1:
                            raise AssertionError((s, actual, t0, t1))
                        samples[s].append(((t1-t0)&0xffffffff)/(nops*ITERS))
                med = {s: round(statistics.median(v), 4) for s,v in samples.items()}
                yield [kib, group, first, peer if first != peer else "",
                       "same" if same else "disjoint", med[first], med[peer] if first != peer else ""]
    finally:
        mod.devmem_free(ctrl)
        mod.devmem_free(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order", default=ORDER)
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--sizes", nargs="+", type=int, default=(24, 30, 32, 36, 48, 60, 64, 72, 96))
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    if args.first not in range(SMS) or min(args.sizes) < 1 or args.repeat < 1:
        parser.error("invalid primary SM, loop size or repeat count")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("KiB_each relation first second code first_cyc_nop second_cyc_nop".split())
    order = topology(args.order)
    for kib in args.sizes:
        writer.writerows(measure(kib, order, args.first, args.repeat))
        sys.stdout.flush()


if __name__ == "__main__":
    main()
