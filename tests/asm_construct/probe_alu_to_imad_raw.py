#!/usr/bin/env python3
"""RTX 5090 ALU -> IMAD.LO GPR visibility and directional ALU/FMA recurrences."""
import argparse
import collections
import gzip
import itertools
import json
import struct
import tempfile
from pathlib import Path

import probe_alulite_latency as lite
import probe_aluheavy_latency as heavy
from assembler.runner import reset_context
from probe_fixed_raw_mio_return import checked_module, load_image, native_template


# The canonical Ra read matches the previous FMA producer survey. The other
# three forms add seven using the same two settled registers in permuted slots.
SOURCES = {
    "Ra/RZ": "{x}, R60, RZ",
    "Ra": "{x}, R60, R11",
    "Rb": "R60, {x}, R11",
    "Rc": "R60, R11, {x}",
}
GAPS = range(1, 9)
CHAIN = {
    "MOV": ("MOV R40, R50", 0),
    "IADD": ("IADD R40, PT, R50, R11", 7),
    "SEL": ("SEL R40, R50, RZ, PT", 0),
    "IADD3": ("IADD3 R40, R50, R11, R60", 8),
    "LEA": ("LEA R40, R50, R11, 0x0", 7),
    "IABS": ("IABS R40, R50", 0),
    "LOP3": ("LOP3.LUT R40, R50, R60, RZ, 0x96", None),
}
PROLOGUE = [
    "LDCU.64 {UR4,UR5}, c[0x0][0x358];[1:7:{}:1:0]",
    "LDC.64 {R6,R7}, c[0x0][0x380];[2:7:{}:1:0]",
    "MOV32I R11, 0x7;[7:7:{1,2}:8:1]",
    "MOV32I R60, 0x1;[7:7:{}:8:1]",
]
SETTLE = "[7:7:{}:8:1]"
STORE = "STG.E desc[{UR4,UR5}][{R6,R7}"


def isolated(p, slot, gap, coarse, runtime_ra=False):
    lines = PROLOGUE + [f"{inst};{SETTLE}" for inst in p.setup]
    req = ""
    if runtime_ra:
        # Replace the first setup instruction in place, keeping producer PC fixed.
        lines[len(PROLOGUE)] = "LDC R24, c[0x0][0x388];[3:7:{}:8:1]"
        req = "3"
    lines += [f"MOV32I R40, {p.poison:#x};[7:7:{{{req}}}:15:1]",
              "NOP;[7:7:{}:15:1]", f"{p.inst};[7:7:{{}}:1:1]"]
    lines += lite.filler(gap, coarse)
    operands = SOURCES[slot].format(x="R40")
    return lines + [f"IMAD R50, {operands};{SETTLE}",
                    f"{STORE}], R50;{SETTLE}", f"{STORE}+4], R40;{SETTLE}"]


def loop_program(inst, consume, gap, seed, extra_setup, pad, alternate=None, loops=64):
    lines = PROLOGUE + extra_setup + [f"MOV32I R{reg}, {value:#x};{SETTLE}"
                        for reg, value in ((42, seed), (50, seed), (40, 100), (80, loops))]
    lines += ["NOP;[7:7:{}:1:1]"] * pad
    lines += ["CS2R {R32,R33}, SR_CLOCKLO;[7:7:{}:5:0]", "#def_label(loop)"]
    for i in range(16):
        use = alternate if alternate and i % 2 else consume
        lines.extend([f"{inst};[7:7:{{}}:{gap}:1]", f"{use};{SETTLE}"])
    lines += [f"IADD32I R80, PT, R80, -0x1;{SETTLE}",
              "ISETP.NE.AND P0, PT, R80, RZ, PT;[7:7:{}:13:1]",
              "@P0 BRA #label(loop);[7:7:{}:5:1]",
              "CS2R {R34,R35}, SR_CLOCKLO;[7:7:{}:8:1]",
              f"{STORE}], R50;{SETTLE}", f"{STORE}+4], R32;{SETTLE}",
              f"{STORE}+8], R34;{SETTLE}"]
    return lines


def recurrence(name, slot, gap, independent, pad):
    # The IMAD -> ALU return edge has fixed stall 8. Both operands used as a
    # dependent/independent input (R40/R42) have the same bank parity.
    inst, increment = CHAIN[name]
    operands = SOURCES[slot].format(x="R42" if independent else "R40")
    expected = 5
    for _ in range(1024):
        # LOP3 computes x XOR 1. All other chosen forms are x + constant.
        produced = (expected ^ 1) if increment is None else (expected + increment)
        expected = (5 if independent else produced) + 7
    return loop_program(inst, f"IMAD R50, {operands}", gap, 5, [], pad), expected


# Use consecutive FP32 bit patterns near 1.0. Integer +1 and floating
# addition of one ULP are both exact throughout the 1024-step recurrence.
CROSS_PRODUCERS = {
    "IADD": ("IADD R40, PT, R50, R11", 7),
    "IADD3": CHAIN["IADD3"],
    "FADD": ("FADD R40, R50, R25", 1),
    "FFMA": ("FFMA R40, R50, R26, R25", 1),
    "IMAD": ("IMAD R40, R50, R60, R11", 7),
}
CROSS_CONSUMERS = {
    "FADD": "FADD R50, {x}, R25",
    "IADD": "IADD R50, PT, {x}, R60",
    "IADD3": "IADD3 R50, {x}, R60, RZ",
}


def cross(name, consumer, gap, independent, pad):
    seed = 0x3f800000
    inst, increment = CROSS_PRODUCERS[name]
    consume = CROSS_CONSUMERS[consumer].format(x="R42" if independent else "R40")
    setup = [f"MOV32I R25, 0x34000000;{SETTLE}", f"MOV32I R26, 0x3f800000;{SETTLE}"]
    expected = seed + (1 if independent else 1024 * (increment + 1))
    return loop_program(inst, consume, gap, seed, setup, pad), expected


def sample_inputs(template, lines, words, reps, params):
    mod = checked_module(load_image(template, lines))
    buf = mod.devmem_alloc(4 * words)
    hist = {param: collections.Counter() for param in params}
    try:
        for rep in range(reps + 1):
            for param in (params if rep % 2 else reversed(params)):
                mod.device_write(buf, b'\xa5' * (4 * words))
                mod.launch("rfprobe", grid=(1,), block=(1,), args=[buf, param])
                mod.synchronize()
                values = struct.unpack(f"<{words}I", mod.device_read(buf, 4 * words))
                if words == 3:
                    values = (values[0], (values[2] - values[1]) & 0xffffffff)
                if rep:
                    hist[param][values] += 1
    finally:
        mod.devmem_free(buf)
    return {p: [[*v, n] for v, n in sorted(counts.items())] for p, counts in hist.items()}


# Swapping only the runtime parameter on a loaded kernel prevents a constant
# early payload from passing both controls. Negative inputs distinguish IABS
# from a pass-through. MOV and SEL intentionally copy the input.
TAG_RESULT = {
    "IADD3": lambda x: x + 0x102 + 0x204,
    "LOP3": lambda x: x ^ 0x102 ^ 0x204,
    "LEA": lambda x: (x << 4) + 0x102,
    "IABS": lambda x: -x,
    "IADD": lambda x: x + 0x102,
    "MOV": lambda x: x,
    "SEL": lambda x: x,
}


def isolated_cases(template, p, name, slot, gap, coarse, reps, tagged):
    offset = 0 if slot == "Ra/RZ" else 7
    params = (0xff010205, 0xfe234567) if tagged else (0,)
    if tagged:
        setup = list(p.setup)
        if len(setup) > 1:
            setup[1] = "MOV32I R27, 0x102"
        if len(setup) > 2:
            setup[2] = "MOV32I R28, 0x204"
        p = heavy.Producer(tuple(setup), p.inst)
    lines = isolated(p, slot, gap, coarse, runtime_ra=tagged)
    samples = sample_inputs(template, lines, 2, reps, params)
    for param, hist in samples.items():
        fresh = TAG_RESULT[name](param) & 0xffffffff if tagged else p.fresh
        if any(producer != fresh for _, producer, _ in hist):
            raise RuntimeError((name, slot, gap, hist, fresh))
        meta = dict(consumer="IMAD", slot=slot, layout="coarse" if coarse else "fine",
                    poison=p.poison + offset)
        if tagged:
            meta["input"] = param
        yield dict(**meta, expected=(fresh + offset) & 0xffffffff, hist=hist)


def negative_iabs(slot, gap, independent, pad):
    # Always store a negative number in R50. Alternating two odd-bank biases
    # advances its magnitude by three per two steps, avoiding abs(x)-C's
    # two-state cycle. An early copy of Ra differs from each actual result.
    seed = -4096
    operands = SOURCES[slot].format(x="R42" if independent else "R40")
    consume = f"IMAD R50, {operands}"
    biases = (65536, 65539)
    setup = [f"MOV32I R{reg}, {(-bias) & 0xffffffff:#x};{SETTLE}"
             for reg, bias in zip((11, 13), biases)]
    expected = seed
    for i in range(1024):
        expected = (seed if independent else abs(expected)) - biases[i % 2]
        assert expected < 0
    lines = loop_program("IABS R40, R50", consume, gap, seed & 0xffffffff, setup, pad,
                         alternate=consume.replace("R11", "R13"))
    return lines, expected & 0xffffffff


def chain_case(template, mode, name, target, gap, independent, pad, reps):
    if mode == "negative":
        lines, expected = negative_iabs(target, gap, independent, pad)
        consumer, slot = "IMAD", target
    elif mode == "chain":
        lines, expected = recurrence(name, target, gap, independent, pad)
        consumer, slot = "IMAD", target
    else:
        lines, expected = cross(name, target, gap, independent, pad)
        consumer, slot = target, "Ra"
    hist = sample_inputs(template, lines, 3, reps, (0,))[0]
    return dict(consumer=consumer, slot=slot, independent=independent,
                pad=pad, expected=expected, hist=hist)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("isolated", "tags", "chain", "cross", "negative"))
    ap.add_argument("--reps", type=int, default=12)
    ap.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()
    if args.reps < 1:
        ap.error("--reps must be positive")
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), args.ptxas)
    results = []
    catalog = {n: heavy.Producer(p.setup, p.inst) for n, p in lite.GPR_PRODUCERS.items()}
    catalog.update(heavy.GPR_PRODUCERS)
    is_isolated = args.mode in ("isolated", "tags")
    if is_isolated:
        edges = list(itertools.product(TAG_RESULT if args.mode == "tags" else catalog, SOURCES))
    elif args.mode in ("chain", "negative"):
        names = CHAIN if args.mode == "chain" else ("IABS",)
        edges = list(itertools.product(names, ("Ra", "Rb", "Rc")))
    else:
        edges = [(n, c) for n in CROSS_PRODUCERS
                 for c in (("FADD",) if n in ("IADD", "IADD3") else ("IADD", "IADD3"))]
    settings = list(itertools.product(GAPS, (False, True)))
    # Exact isolated instances are revisited in the opposite order. Change
    # loop alignment separately to avoid conflating placement with run order.
    for order in ("forward", "reverse"):
        for name, target in (edges if order == "forward" else reversed(edges)):
            reset_context()
            for gap, variant in (settings if order == "forward" else reversed(settings)):
                if is_isolated:
                    cases = isolated_cases(template, catalog[name], name, target, gap,
                                           variant, args.reps, args.mode == "tags")
                else:
                    cases = (chain_case(template, args.mode, name, target, gap, variant,
                                        pad, args.reps) for pad in range(4))
                for case in cases:
                    if (gap == 8 or case.get("independent")) and any(
                            row[0] != case["expected"] for row in case["hist"]):
                        raise RuntimeError((name, target, gap, case))
                    results.append(dict(producer=name, gap=gap, order=order, **case))
            print(order, name, target, flush=True)
    columns = ["consumer_word", "settled_producer" if is_isolated
               else "loop_clocks", "launches"]
    data = dict(gpu="RTX 5090", mode=args.mode, columns=columns, reps=args.reps, cases=results)
    args.output.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
