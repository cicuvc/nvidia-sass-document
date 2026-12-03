#!/usr/bin/env python3
"""Hold IADD3/FADD counts fixed and vary the number of dependent crossings."""
import argparse
import gzip
import json
import tempfile
from itertools import product
from pathlib import Path

from probe_alu_to_imad_raw import PROLOGUE, SETTLE, STORE
from probe_scalar_raw_chain_recheck import MIXED, warp_samples
from probe_fixed_raw_mio_return import native_template
from assembler.runner import reset_context


def program(names, policy, independent, pad):
    loops = 16
    seed = 0x3f803c00
    lines = PROLOGUE + [f"MOV32I R{reg}, {value:#x};{SETTLE}"
                        for reg, value in ((25, 0x34000000), (40, 100), (42, seed),
                                           (50, seed), (80, loops))]
    lines += ["NOP;[7:7:{}:1:1]"] * pad
    lines += ["CS2R {R32,R33}, SR_CLOCKLO;[7:7:{}:5:0]", "#def_label(loop)"]
    crossings = [op != names[(i+1) % len(names)] for i, op in enumerate(names)]
    for i, op in enumerate(names):
        src, dst = (50, 40) if i % 2 == 0 else (40, 50)
        extra = (policy == "all5" or (policy == "boundary" and crossings[i])
                 or (policy == "shifted" and crossings[i-1]))
        inst = MIXED[op].format(src=f"R{42 if independent else src}", dst=f"R{dst}")
        lines.append(f"{inst};[7:7:{{}}:{4 + int(extra)}:1]")
    lines += [f"IADD32I R80, PT, R80, -0x1;{SETTLE}",
              "ISETP.NE.AND P0, PT, R80, RZ, PT;[7:7:{}:13:1]",
              "@P0 BRA #label(loop);[7:7:{}:5:1]",
              "CS2R {R34,R35}, SR_CLOCKLO;[7:7:{}:8:1]",
              f"{STORE}], R50;{SETTLE}", f"{STORE}+4], R32;{SETTLE}",
              f"{STORE}+8], R34;{SETTLE}"]
    return lines, seed + (1 if independent else loops * len(names))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--reps", type=int, default=12)
    p.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    args = p.parse_args()
    if args.reps < 1:
        p.error("--reps must be positive")
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), args.ptxas)
    cases = []
    for run_length in (1, 2, 4, 8):
        reset_context()
        policies = ["all4", "boundary", "all5"]
        if run_length > 1:
            policies.append("shifted")
        block = ["IADD3"] * run_length + ["FADD"] * run_length
        for length, policy, pad, independent in product((32, 64), policies, range(4),
                                                        (False, True)):
            lines, expected = program(block * (length // len(block)), policy, independent, pad)
            hist = warp_samples(template, lines, args.reps)
            if (independent or policy == "all5") and any(v != expected for v, t, n in hist):
                raise ValueError((run_length, length, policy, pad, hist))
            cases.append(dict(run=run_length, length=length, policy=policy, pad=pad,
                              independent=independent, expected=expected, hist=hist))
    data = dict(gpu="RTX 5090", lanes=32, loops=16, reps=args.reps,
                columns=["final_word", "loop_clocks", "launches"], cases=cases)
    args.output.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))


if __name__ == "__main__":
    main()
