"""Compare post-BAR progress and shared data with one deliberately late warp.

Run on sm120. Short gaps intentionally race a shared store. The second clock
measures progress past the selected instruction, not its completion time.
"""
import argparse
import csv
from itertools import combinations, product
from pathlib import Path
from statistics import median
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble


OPS = {
    "MOV": ("MOV R14, R3", 7, 7),
    "UIADD3": ("UIADD3 UR12, UR4, UR5, URZ", 7, 7),
    "UMOV": ("UMOV UR12, UR4", 7, 7),
    "NOP": ("NOP", 7, 7),
    "MUFU": ("MUFU.RCP R14, R3", 2, 7),
    "MEMBAR": ("MEMBAR.ALL.CTA", 7, 7),
    "FENCE": ("FENCE.VIEW.ASYNC.S", 2, 7),
    "UTMACMDFLUSH": ("UTMACMDFLUSH", 7, 2),
    "LDS": ("LDS R14, [RZ]", 2, 7),
}


def source(op, gap, defer, bar_eg=0, op_gap=8, op_eg=0, middle=(), chain=0):
    delay = " NOP;[7:7:{}:10:0]\n" * 100
    bar = "BAR.SYNC" + (".DEFER_BLOCKING" if defer else "")
    body = [f" {bar} 0x1;[7:7:{{}}:{gap}:{bar_eg}]"]
    init = ""
    result = "R14"
    if chain:
        init = " UMOV UR12, 0;[7:7:{}:10:0]\n"
        result = "UR12"
        body.extend([f" UIADD3 UR12, UR12, 1, URZ;[7:7:{{}}:8:{op_eg}]"] * chain)
    # Independent instructions split the BAR -> LDS distance without touching R14.
    fillers = (OPS["UIADD3"][0], "MOV R20, R3")
    for i, (stall, eg) in enumerate(middle):
        body.append(f" {fillers[i]};[7:7:{{}}:{stall}:{eg}]")
    if op != "CLOCK":
        instr, wr, rd = OPS[op]
        if chain and op == "UMOV":
            instr = "UMOV UR14, UR12"
        body.append(f" {instr};[{wr}:{rd}:{{}}:{op_gap}:{op_eg}]")
    return """#fn bar(out<8>) {
 #pragma SHARED(1024)
 LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
 LDC.64 {R6,R7}, #param(out);[1:7:{}:1:0]
 S2R R2, SR_TID.X;[2:7:{}:1:0]
""" + init + """ MOV R3, 1;[7:7:{}:5:0]
 MOV R14, RZ;[7:7:{}:5:0]
 IMAD.WIDE.U32 {R8,R9}, R2, 0x10, {R6,R7};[7:7:{0,1,2}:6:0]
 ISETP.EQ.AND P1, PT, R2, 32, PT;[7:7:{}:13:1]
 ISETP.LT.AND P0, PT, R2, 32, PT;[7:7:{}:13:1]
 @P1 STS [RZ], RZ;[7:0:{}:5:0]
 BAR.SYNC 0x0;[7:7:{0}:6:0]
 @P0 BRA #label(test);[7:7:{}:6:0]
""" + delay + """
 @P1 STS [RZ], R3;[7:1:{}:6:0]
 #def_label(test)
 CS2R {R12,R13}, SR_CLOCKLO;[7:7:{1}:5:0]
""" + "\n".join(body) + """
 CS2R {R16,R17}, SR_CLOCKLO;[7:7:{}:10:0]
 MOV R13, """ + result + """;[7:7:{2}:5:0]
 MOV R14, R16;[7:7:{}:5:0]
 MOV R15, RZ;[7:7:{}:6:0]
 STG.E.128 desc[{UR4,UR5}][{R8,R9}], {R12,R13,R14,R15};[7:3:{}:5:0]
 EXIT;[7:7:{3}:5:0]
}"""


def measure(op, gap, defer, repeats, bar_eg=0, op_gap=8, op_eg=0, middle=(), chain=0):
    text = source(op, gap, defer, bar_eg, op_gap, op_eg, middle, chain)
    module = CudaModule(assemble(text, strict_deps=True))
    ptr = module.devmem_alloc(64 * 16)
    arrival, elapsed, old = [], [], 0
    try:
        for _ in range(repeats):
            module.launch("bar", block=(64,), args=[ptr])
            data = module.device_read(ptr, 64 * 16)
            start, value, after = struct.unpack_from("<3I", data)
            late, = struct.unpack_from("<I", data, 32 * 16)
            arrival.append((late - start) & 0xffffffff)
            elapsed.append((after - start) & 0xffffffff)
            if chain and any(v != chain for _, v, _, _ in struct.iter_unpack("<4I", data)):
                raise ValueError("incorrect UIADD3 accumulator")
            if op == "LDS":
                if value not in (0, 1):
                    raise ValueError(f"unexpected shared word {value}")
                old += value == 0
    finally:
        module.devmem_free(ptr)
    early = sum(t < a for t, a in zip(elapsed, arrival))
    return median(arrival), median(elapsed), early, old if op == "LDS" else "-", repeats


def chains(repeats):
    """Time a dependent UIADD3 chain with or without a trailing UMOV."""
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("defer", "eg", "adds", "tail", "warp1_before", "warp0_after",
                     "early", "samples"))
    for defer, eg, count, op in product((0, 1), (0, 1), (1, 2, 4, 8, 16, 32, 64),
                                        ("CLOCK", "UMOV")):
        before, after, early, _, n = measure(op, 10, defer, repeats, eg, 8, eg, chain=count)
        writer.writerow((defer, eg, count, op, before, after, early, n))


def controls(repeats):
    """Cross both BAR modes with EG bits at fixed stalls, then split the gap."""
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("defer", "op", "bar", "middle", "op_ctl", "warp1_before",
                     "warp0_after", "early", "old", "samples"))

    def ctl(stall, eg):
        return f"W{stall}" + ("EG" if eg else "")

    def run(op, gap, defer, bar_eg, op_gap=8, op_eg=0, middle=()):
        result = measure(op, gap, defer, repeats, bar_eg, op_gap, op_eg, middle)
        mid = "+".join(ctl(*c) for c in middle) or "-"
        op_ctl = "-" if op == "CLOCK" else ctl(op_gap, op_eg)
        writer.writerow((defer, op, ctl(gap, bar_eg), mid, op_ctl, *result))

    for gap, defer, bar_eg in product((1, 2, 3, 4, 5, 6, 10), range(2), range(2)):
        run("CLOCK", gap, defer, bar_eg)
        for op, stall, eg in product(("UIADD3", "UMOV", "LDS"), (1, 2, 3, 4, 8), range(2)):
            run(op, gap, defer, bar_eg, stall, eg)

    # All positive partitions of 4..6 stalls across BAR and one or two fillers.
    for total, count, defer in product((4, 5, 6), (1, 2), range(2)):
        for cuts in combinations(range(1, total), count):
            gaps = [b - a for a, b in zip((0,) + cuts, cuts + (total,))]
            for bits in product(range(2), repeat=count + 1):
                middle = tuple(zip(gaps[1:], bits[1:]))
                run("LDS", gaps[0], defer, bits[0], middle=middle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=64)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--controls", action="store_true",
                       help="sweep DEFER_BLOCKING, END_GROUP and split BAR gaps as CSV")
    group.add_argument("--chains", action="store_true",
                       help="sweep lengths of dependent UIADD3 chains as CSV")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.chains:
        chains(args.repeats)
    elif args.controls:
        controls(args.repeats)
    else:
        print("defer op gap warp1_before warp0_after early old samples")
        for operation in OPS:
            print(1, operation, 10, *measure(operation, 10, True, args.repeats))
        print(0, "MOV", 10, *measure("MOV", 10, False, args.repeats))
        for deferred in (True, False):
            for stall in range(1, 7):
                print(int(deferred), "LDS", stall, *measure("LDS", stall, deferred, args.repeats))
