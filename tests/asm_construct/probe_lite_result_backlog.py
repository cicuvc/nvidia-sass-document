#!/usr/bin/env python3
"""GB202: same-bank LDG returns against a burst of distinct full-rate Lite results.

Compare LDG destination parity with the producer prefix. Optionally change
the final producers' pipe or bank independently. With consumers enabled,
measure the last four results in order or in reverse; mask bit 0 names the
newest producer. Times cover issue through each CS2R, plus any stalls.
"""
import argparse
from collections import Counter
from itertools import product
import gzip
import json
from pathlib import Path
import random
import struct
import tempfile

from probe_fixed_result_queue_pressure import ADDR, FAST, OUT, SEED, SETTLE, SOURCE, STRIDE, clock
from probe_fixed_raw_mio_return import checked_module, load_image, native_template
from assembler.runner import reset_context

LOADS = 12
MASK = 0xFFFFFFFF
PARAMS = ("pipe", "count", "bank", "pressure", "pad", "order", "gap", "reference", "pc_pad", "switch_tail", "opposite_tail")


def float_word(value):
    return struct.unpack("<I", struct.pack("<f", value))[0]


def word_float(value):
    return struct.unpack("<f", struct.pack("<I", value))[0]


def producer(pipe, rd, index, stall):
    args = f"R28, R{121 + 2 * index}"
    op = f"FFMA R{rd}, {args}, RZ" if pipe == "ffma" else f"IADD R{rd}, PT, {args}"
    return f"{op};[7:7:{{}}:{stall}:0]"


def producer_pipes(first_pipe, count, switch_tail):
    second_pipe = "iadd" if first_pipe == "ffma" else "ffma"
    return [second_pipe if count - switch_tail <= i < count else first_pipe for i in range(32)]


def kernel(pipe, count, bank, pressure, pad, order, gap, reference, pc_pad, switch_tail, opposite_tail):
    pipes = producer_pipes(pipe, count, switch_tail)
    indices = list(range(count - 4, count)) if order != "none" else []
    if order == "reverse":
        indices.reverse()
    parities = [bank ^ (count - opposite_tail <= i < count) for i in range(32)]
    dests = [56 + 2 * i + parity for i, parity in enumerate(parities)]
    refs = [184 + 2 * i + parity for i, parity in enumerate(parities)]
    load_bank = bank ^ (pressure == "other")
    loads = [32 + 2 * i + load_bank for i in range(LOADS)]
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[3:7:{}:1:0]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[0:7:{}:1:0]",
        "S2R R4, SR_TID.X;[2:7:{}:1:0]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x100, {R2,R3};[7:7:{0,2}:8:0]",
        f"IMAD R28, R4, 0x1000, RZ;{SETTLE}",
        f"IADD3 R28, R28, 0x3f800000, RZ;{SETTLE}",
        f"MOV32I R23, 0x101;{SETTLE}",
    ]
    # A fixed prologue keeps the start PC unchanged across all burst lengths.
    for i in range(32):
        factor = float_word(i + 2) if pipes[i] == "ffma" else (i + 1) << 10
        lines.extend((f"MOV32I R{121 + 2 * i}, {factor:#x};{SETTLE}",
                      producer(pipes[i], refs[i], i, 8),
                      f"MOV32I R{dests[i]}, {0x41010000 + i:#x};{SETTLE}"))
    addrs = [f"{ADDR}+{SOURCE + 4 * i:#x}]" for i in range(LOADS)]
    lines.append("NOP;[7:7:{3}:8:0]")
    for addr in addrs:
        lines.extend((f"LDG.E R12, {addr};[4:7:{{}}:1:0]", "NOP;[7:7:{4}:1:0]"))
    lines.extend([f"NOP;{SETTLE}"] * 4)
    lines.extend([f"NOP;{FAST}"] * pc_pad)
    lines.append(clock(16))
    for rd, addr in zip(loads, addrs):
        lines.append(f"NOP;{FAST}" if pressure == "off" else f"LDG.E R{rd}, {addr};[4:7:{{}}:1:0]")
    lines.extend([f"NOP;{FAST}"] * pad)
    for i, rd in enumerate(dests[:count]):
        lines.append(producer(pipes[i], rd, i, gap if i == count - 1 else 1))
    for j, i in enumerate(indices):
        rs = refs[i] if reference else dests[i]
        if pipes[i] == "ffma":
            lines.append(f"IADD R{24 + j}, PT, R{rs}, R23;{FAST}")
        else:
            lines.append(f"FADD R{24 + j}, R{rs}, 0f3f800000;{FAST}")
    lines += [clock(18), clock(20, wait=pressure != "off")] + [f"NOP;{SETTLE}"] * 12
    regs = [16, 18, 20] + dests[:count] + list(range(24, 24 + len(indices)))
    if pressure != "off":
        regs += loads
    for i, rd in enumerate(regs):
        lines.append(f"STG.E {OUT}+{4 * i:#x}], R{rd};{SETTLE}")
    return lines, indices


def measure(template, case, reps):
    pipe, count, bank, pressure, pad, order, gap, reference, pc_pad, switch_tail, opposite_tail = case
    lines, indices = kernel(*case)
    mod = checked_module(load_image(template, lines))
    image = bytes([0xa5]) * SOURCE + struct.pack("<12I", *(SEED + i for i in range(LOADS)))
    buf = mod.devmem_alloc(len(image))
    expected = []
    pipes = producer_pipes(pipe, count, switch_tail)
    for lane in range(32):
        base = 0x3f800000 + lane * 0x1000
        words = [float_word(word_float(base) * (i + 2)) if pipes[i] == "ffma"
                 else base + ((i + 1) << 10) for i in range(count)]
        taps = [words[i] + 0x101 if pipes[i] == "ffma"
                else float_word(word_float(words[i]) + 1.0) for i in indices]
        expected.append((words, taps))
    load_values = [] if pressure == "off" else [SEED + i for i in range(LOADS)]
    row = struct.Struct(f"<{3 + count + len(indices) + len(load_values)}I")
    assert row.size <= STRIDE
    hist, examples = Counter(), {}
    try:
        for rep in range(reps + 1):
            mod.device_write(buf, image)
            mod.launch("rfprobe", grid=(1,), block=(32,), args=[buf, 0])
            mod.synchronize()
            data = mod.device_read(buf, SOURCE)
            fail = 0
            clocks = set()
            for lane, (words, taps) in enumerate(expected):
                t0, t1, t2, *values = row.unpack_from(data, lane * STRIDE)
                dt, dw = (t1 - t0) & MASK, (t2 - t0) & MASK
                if not 0 < dt <= dw < 2**31:
                    raise ValueError(("clock", case, lane, dt, dw))
                clocks.add((dt, dw))
                if values[:count] != words or values[count + len(taps):] != load_values:
                    raise ValueError(("settled payload", case, lane, values, words, load_values))
                for j, (got, want) in enumerate(zip(values[count:count + len(taps)], taps)):
                    if got != want:
                        if reference:
                            raise ValueError(("reference tap", case, j, lane, got, want))
                        # Mask bit 0 always means the newest producer, in either read order.
                        age = count - 1 - indices[j]
                        fail |= 1 << age
                        if rep:
                            examples.setdefault(age, [lane, got, want])
            (times,) = clocks
            if rep:
                hist[(*times, fail)] += 1
    finally:
        mod.devmem_free(buf)
    return dict(zip(PARAMS, case), hist=[[*k, v] for k, v in sorted(hist.items())], examples=examples)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pipes", nargs="+", choices=("ffma", "iadd"), default=["ffma", "iadd"])
    p.add_argument("--counts", nargs="+", type=int, choices=range(4, 33), default=[8, 16, 24, 32])
    p.add_argument("--banks", nargs="+", type=int, choices=(0, 1), default=[0, 1])
    p.add_argument("--pressure", nargs="+", choices=("off", "same", "other"), default=["off", "same", "other"])
    p.add_argument("--pads", nargs="+", type=int, default=[12, 24])
    p.add_argument("--orders", nargs="+", choices=("none", "forward", "reverse"), default=["none", "forward", "reverse"])
    p.add_argument("--gaps", nargs="+", type=int, choices=range(1, 9), default=[1, 3, 4, 5])
    p.add_argument("--pc-pad", nargs="+", type=int, default=[0])
    p.add_argument("--switch-tail", type=int, nargs="+", default=[0],
                   help="send the last N producers to the opposite Lite pipe")
    p.add_argument("--opposite-tail", type=int, nargs="+", default=[0],
                   help="send the last N producer destinations to the opposite RF bank")
    p.add_argument("--reps", type=int, default=16)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.reps <= 0 or min(args.pads + args.pc_pad) < 0:
        p.error("reps must be positive and padding nonnegative")
    if min(args.switch_tail + args.opposite_tail) < 0 or max(args.switch_tail + args.opposite_tail) >= min(args.counts):
        p.error("a switched tail must be nonnegative and shorter than every burst")
    cases = []
    for prefix in product(args.pipes, args.counts, args.banks, args.pressure, args.pads, args.orders):
        if prefix[-1] == "none":
            cases.append((*prefix, 1, False))
        else:
            cases.extend((*prefix, gap, ref) for gap, ref in product(args.gaps, (False, True)))
    cases = [(*case, pc_pad, switch_tail, opposite_tail)
             for case, pc_pad, switch_tail, opposite_tail
             in product(cases, args.pc_pad, args.switch_tail, args.opposite_tail)]
    random.Random(5090).shuffle(cases)
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas", live_regs=250,
                                   padding_stores=max(args.pads))
    rows = []
    for i, case in enumerate(cases):
        if i % 32 == 0:
            reset_context()
        rows.append(measure(template, case, args.reps))
    report = dict(gpu="RTX 5090", reps=args.reps, rows=rows,
                  hist_columns=["clocks_through_burst_and_taps", "clocks_through_wait", "failed_age_mask", "launches"])
    args.output.write_bytes(gzip.compress(json.dumps(report, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
