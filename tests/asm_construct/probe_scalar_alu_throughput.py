#!/usr/bin/env python3
"""Time independent GB202 Heavy/Lite ALU streams with a single full warp."""
import argparse
import gzip
import json
import statistics
import tempfile
from pathlib import Path

from probe_alu_to_imad_raw import PROLOGUE, SETTLE, STORE
from probe_fixed_raw_mio_return import native_template
from probe_scalar_pipe_catalog import GROUPS, OPS
from probe_scalar_raw_chain_recheck import warp_samples

MIXES = [
    ("iadd3", "lop3"), ("iadd3", "mov"), ("iadd3", "iadd"), ("iadd3", "isetp"),
    ("shf", "mov"), ("lop3", "iadd32i"), ("mov", "isetp"), ("iadd3", "nop"),
]


def window(names, length):
    lines = PROLOGUE + [f"MOV32I R{reg}, {value:#x};{SETTLE}"
                        for reg, value in ((24, 0x40003c00), (27, 0x3f803c00), (80, 16))]
    lines += ["#def_label(loop)", "CS2R {R32,R33}, SR_CLOCKLO;[7:7:{}:5:0]"]
    for i in range(length):
        name = names[i % len(names)]
        # One even and one odd RF source at most. Rotate ordinary and predicate
        # outputs, except the whole-file R2P and architecturally discarded PT.
        inst = OPS[name].instruction(i).replace("R28", "RZ")
        if name in {"isetp", "fsetp", "psetp", "plop3", "hsetp2"}:
            inst = inst.replace("P0,", f"P{2 * (i % 3)},").replace("P1,", f"P{2 * (i % 3) + 1},")
        lines.append(f"{inst};[7:7:{{}}:1:0]")
    lines += ["CS2R {R34,R35}, SR_CLOCKLO;[7:7:{}:8:0]",
              f"IADD32I R80, PT, R80, -0x1;{SETTLE}",
              "ISETP.NE.AND P6, PT, R80, RZ, PT;[7:7:{}:13:1]",
              "@P6 BRA #label(loop);[7:7:{}:5:1]",
              f"{STORE}], R80;{SETTLE}", f"{STORE}+4], R32;{SETTLE}",
              f"{STORE}+8], R34;{SETTLE}"]
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    args = parser.parse_args()
    names = GROUPS["int_pipe"] + ["hmnmx2", "hset2", "hsetp2", "viadd", "nop", "iadd3_1r"]
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), args.ptxas)
    for stream in [(name,) for name in names] + MIXES:
        medians = []
        for length in (64, 128):
            hist = warp_samples(template, window(stream, length), 12)
            if any(value != 0 or clocks < length or clocks > 10000 for value, clocks, count in hist):
                raise ValueError((stream, length, hist))
            medians.append(statistics.median(t for _, t, n in hist for _ in range(n)))
            rows.append(dict(stream=stream, length=length, histogram=hist))
        print("+".join(stream), (medians[1] - medians[0]) / 64, flush=True)
    data = dict(device="RTX 5090", warp_lanes=32, warm_loop_iterations=15, reps=12,
                histogram_columns=["loop_counter", "last_window_clocks", "launches"], rows=rows)
    args.output.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))


if __name__ == "__main__":
    main()
