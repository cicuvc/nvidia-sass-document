#!/usr/bin/env python3
"""Separate parity write pressure from scalar issue/admission and LDG retirement on GB202."""

import argparse
from collections import Counter
import gzip
from itertools import product
import json
from pathlib import Path
import random
import struct
import tempfile

from probe_fixed_raw_mio_return import checked_module, load_image, native_template
from assembler.runner import reset_context

FAST = "[7:7:{}:1:0]"
SETTLE = "[7:7:{}:8:0]"
ADDR = "desc[{UR4,UR5}][{R2,R3}"
OUT = "desc[{UR4,UR5}][{R8,R9}"
STRIDE = 256
SOURCE = STRIDE * 32
SEED = 0x52710000
POISON = 0x12345678


def clock(rd, wait=False):
    req = "4" if wait else ""
    return f"CS2R {{R{rd},R{rd + 1}}}, SR_CLOCKLO;[7:7:{{{req}}}:1:0]"


def tensor(dest):
    group = ",".join(f"R{dest + i}" if dest is not None else "RZ" for i in range(4))
    return f"IMMA.16816.U8.U8 {{{group}}}, {{RZ,RZ}}.ROW, RZ.COL, {{RZ,RZ,RZ,RZ}}, !UPT;{FAST}"


def scalar(body, expected, op, index, layout, rotate=True):
    parity = {"E": 0, "O": 1, "EO": index % 2, "OE": 1 - index % 2}[layout]
    reg = 56 + 2 * (index % 16 if rotate else index) + parity
    body.append(f"{op} R{reg}, R24, R25, R26;[7:7:{{}}:1:0:7]")
    expected[reg] = 0x3FC00000 if op == "FFMA" else 0x3F000000


def kernel(case, tail=None):
    # All 32 lanes execute. Constants are 1.0, 1.0, 0.5. Source banks and
    # reuse hints of FFMA/IMAD never change when moving their destinations.
    init = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[3:7:{}:1:0]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[0:7:{}:1:0]",
        "S2R R4, SR_TID.X;[2:7:{}:1:0]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x100, {R2,R3};[7:7:{0,2}:8:0]",
    ]
    for r, v in [(24, 0x3F800000), (25, 0x3F800000), (26, 0x3F000000)]:
        init.append(f"MOV32I R{r}, {v:#x};{SETTLE}")
    expected = {}
    warm = []
    body = [clock(16)]
    mode, loads, layout, family, count, pad, load_bank, blocks, tensor_write = case
    idx = 0
    if mode == "ldg":
        for i in range(loads):
            addr = f"{ADDR}+{SOURCE + 4 * i:#x}]"
            warm.append(f"LDG.E R12, {addr};[4:7:{{}}:1:0]")
            warm.append("NOP;[7:7:{4}:1:0]")
            rd = 32 + 2 * i + load_bank
            body.append(f"LDG.E R{rd}, {addr};[4:7:{{}}:1:0]")
            expected[rd] = SEED + i
        body += [f"NOP;{FAST}"] * pad
    for block in range(blocks):
        if mode == "tensor":
            base = 32 + 4 * (block % 4)
            body.append(tensor(base if tensor_write else None))
            for r in range(base, base + 4):
                expected[r] = 0 if tensor_write else POISON
        for j in range(count):
            if family == "F":
                op = "FFMA"
            elif family == "I":
                op = "IMAD"
            elif family in ("FI", "IF"):
                op = ("FFMA", "IMAD")[(j + int(family == "IF")) % 2]
            elif family == "F_then_I":
                op = "IMAD" if j == count - 1 else "FFMA"
            elif family == "I_then_F":
                op = "FFMA" if j == count - 1 else "IMAD"
            dst_layout = layout
            if layout in ("hot3_F", "hot3_I"):
                # The named family always writes hot. One of each pair of
                # instructions of the other family writes the opposite bank.
                cold_family = "IMAD" if layout == "hot3_F" else "FFMA"
                cold = op == cold_family and j % 4 >= 2
                dst_layout = "EO"[load_bank ^ cold]
            scalar(body, expected, op, idx, dst_layout, rotate=tail is None)
            idx += 1
    if tail is not None:
        tail_op, tail_count = tail
        for i in range(tail_count):
            scalar(body, expected, tail_op, idx + i, "EO"[load_bank], rotate=False)
    body += [clock(18), clock(20, wait=bool(loads))]
    init += [
        f"MOV32I R{r}, {POISON:#x};{SETTLE}"
        for r in (range(32, 120) if tail is not None else sorted(expected))
    ]
    init += ["NOP;[7:7:{3}:8:0]"] + warm + [f"NOP;{SETTLE}"] * 4
    stores = [f"NOP;{SETTLE}"] * 12
    regs = [16, 18, 20] + sorted(expected)
    for i, r in enumerate(regs):
        stores.append(f"STG.E {OUT}+{i * 4:#x}], R{r};{SETTLE}")
    return init + body + stores, [expected[r] for r in sorted(expected)]


def run(template, case, reps, tail=None):
    lines, words = kernel(case, tail)
    mod = checked_module(load_image(template, lines))
    data = bytes([0xA5]) * SOURCE + struct.pack("<12I", *(SEED + i for i in range(12)))
    buf = mod.devmem_alloc(len(data))
    ref = struct.pack(f"<{len(words)}I", *words)
    hist = Counter()
    try:
        for i in range(reps + 1):
            mod.device_write(buf, data)
            mod.launch("rfprobe", grid=(1,), block=(32,), args=[buf, 0])
            mod.synchronize()
            got = mod.device_read(buf, SOURCE)
            clocks = set()
            for off in range(0, SOURCE, STRIDE):
                if got[off + 12 : off + 12 + len(ref)] != ref:
                    raise ValueError(
                        (
                            case,
                            "payload",
                            off,
                            got[off + 12 : off + 12 + len(ref)].hex(),
                            ref.hex(),
                        )
                    )
                clocks.add(struct.unpack_from("<3I", got, off))
            if len(clocks) != 1:
                raise ValueError((case, "lane timestamps", clocks))
            t0, t1, t2 = clocks.pop()
            if i:
                hist[(t1 - t0) & 0xFFFFFFFF, (t2 - t0) & 0xFFFFFFFF] += 1
    finally:
        mod.devmem_free(buf)
    return [list(k) + [n] for k, n in sorted(hist.items())]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("ldg", "tensor", "handoff"))
    ap.add_argument("--reps", type=int, default=24)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--counts", nargs="+", type=int)
    ap.add_argument(
        "--families",
        nargs="+",
        choices=("F", "I", "FI", "F_then_I", "I_then_F"),
        default=["F", "I", "FI", "F_then_I", "I_then_F"],
    )
    ap.add_argument("--blocks", nargs="+", type=int, default=[1, 2, 4, 8, 16, 32])
    ap.add_argument(
        "--loads", nargs="+", type=int, choices=range(13), default=[1, 6, 12]
    )
    ap.add_argument("--pads", nargs="+", type=int, default=[0, 12, 24])
    ap.add_argument(
        "--handoff-layouts",
        nargs="+",
        choices=("E", "O", "EO", "OE", "hot3_F", "hot3_I"),
        default=["E", "O", "EO", "OE"],
    )
    ap.add_argument("--tail-counts", nargs="+", type=int, default=[0, 1, 2, 4, 8])
    ns = ap.parse_args()
    if ns.reps < 1 or any(
        n < 0 for n in (ns.counts or []) + ns.pads + ns.tail_counts + ns.blocks
    ):
        ap.error("counts and padding must be nonnegative, reps must be positive")
    cases = []
    banks = (0, 1)
    if ns.mode == "ldg":
        grid = product(
            ns.loads,
            banks,
            ns.pads,
            ("E", "O"),
            ns.families,
            ns.counts or (8, 16, 24, 32),
        )
        for loads, bank, pad, layout, family, count in grid:
            cases.append(("ldg", loads, layout, family, count, pad, bank, 1, False))
    elif ns.mode == "handoff":
        counts = ns.counts or [24]
        if max(counts) + max(ns.tail_counts) > 32:
            ap.error("handoff supports 32 unique scalar destinations")
        grid = product(
            counts,
            ns.loads,
            ns.pads,
            banks,
            ns.handoff_layouts,
            ("FI", "IF"),
            ns.tail_counts,
        )
        for count, loads, pad, bank, layout, family, tail_count in grid:
            for tail_op in ("FFMA", "IMAD") if tail_count else ("FFMA",):
                cases.append(
                    (
                        "ldg",
                        loads,
                        layout,
                        family,
                        count,
                        pad,
                        bank,
                        1,
                        False,
                        tail_op,
                        tail_count,
                    )
                )
    else:
        grid = product(
            ("E", "O", "EO", "OE"),
            ns.families,
            ns.blocks,
            (False, True),
            ns.counts or [16],
        )
        for layout, family, blocks, write, count in grid:
            cases.append(("tensor", 0, layout, family, count, 0, 0, blocks, write))
    random.Random(5090).shuffle(cases)
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(
            Path(tmp),
            "/usr/local/cuda-13.4/bin/ptxas",
            padding_stores=max(c[4] * c[7] + c[7] + max(c[5] - 24, 0) for c in cases),
            live_regs=128 if ns.mode == "handoff" else 90,
        )
    rows = []
    for i, case in enumerate(cases):
        if i % 32 == 0:
            reset_context()
        hist = run(template, case[:9], ns.reps, case[9:] or None)
        rows.append([*case, hist])
    data = dict(
        gpu="RTX 5090",
        reps=ns.reps,
        columns=[
            "mode",
            "loads",
            "scalar_layout",
            "family",
            "scalar_count_per_block",
            "padding",
            "load_bank",
            "blocks",
            "tensor_writes",
            "hist",
        ],
        hist_columns=[
            "clock_after_fixed_minus_start",
            "clock_after_wait_minus_start",
            "launches",
        ],
        cases=rows,
    )
    if ns.mode == "handoff":
        data["columns"][-1:-1] = ["tail_op", "tail_count"]
    ns.output.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))


if __name__ == "__main__":
    main()
