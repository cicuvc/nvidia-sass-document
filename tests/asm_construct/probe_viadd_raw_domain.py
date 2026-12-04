#!/usr/bin/env python3
"""Compare GB202 VIADD GPR visibility with both ALU leaves and the FMA leaves."""
import argparse
import gzip
import json
from itertools import product
from pathlib import Path
import re
import tempfile

from probe_alu_to_imad_raw import PROLOGUE, SETTLE, STORE, loop_program
from probe_alulite_latency import filler
from probe_scalar_raw_vector_recheck import ADDR, measure
from probe_fixed_raw_mio_return import native_template
from probe_scalar_raw_chain_recheck import MIXED, warp_samples
from assembler.runner import reset_context

OPS = dict(MIXED, VIADD="VIADD.U32 {dst}, {src}, R60")
PARTNERS = ("IADD", "IADD3", "FADD", "FFMA", "IMAD", "HADD2")
FLIP_REG = {"40": "41", "42": "43", "50": "51"}
CARRY = re.compile(r"\bR(40|42|50)\b")


def chain_cases(template, reps):
    # The IADD row and column are the parity-, PC- and source-slot-matched
    # control. Both forms implement the same function on the chosen words.
    pairs = {(a, b) for op in ("IADD", "VIADD") for peer in (*PARTNERS, "VIADD")
             for a, b in ((op, peer), (peer, op))}
    pairs.update((op, op) for op in ("IADD3", "FFMA", "IMAD"))
    setup = [f"MOV32I R{reg}, {val:#x};{SETTLE}" for reg, val in
             ((25, 0x34000000), (26, 0x3f800000), (27, 0x1400))]
    for producer, observer in sorted(pairs):
        reset_context()
        print(producer, observer, flush=True)
        inst = OPS[producer].format(dst="R40", src="R50")
        slots = ("a", "b") if observer in ("IADD", "VIADD") else ("a",)
        for slot, odd, gap, pad, independent in product(slots, (False, True), range(1, 9),
                                                        range(4), (False, True)):
            seed = (0x3f803c00, 0x3fa03c40)[pad % 2]
            src = "R42" if independent else "R40"
            use = OPS[observer].format(dst="R50", src=src)
            if slot == "b":
                use = use.replace(f"{src}, R60", f"R60, {src}")
            lines = loop_program(inst, use, gap, seed, setup, pad, loops=16)
            if odd:
                lines = [CARRY.sub(lambda m: "R" + FLIP_REG[m[1]], line) for line in lines]
            expected = seed + (1 if independent else 512)
            hist = warp_samples(template, lines, reps, expected=expected)
            if (independent or gap == 8) and any(failed for _, _, failed, _ in hist):
                raise ValueError((producer, observer, slot, odd, gap, pad, independent, hist))
            yield dict(producer=producer, observer=observer, slot=slot, parity="odd" if odd else "even",
                       gap=gap, pad=pad, independent=independent, expected=expected, hist=hist)


# For U32 both the original and the produced bits stay in the binades used
# by MIXED, so every partner really adds one to the bit pattern. Saturating
# vectors clamp the high half or byte; lower bits still identify the input.
VECTORS = {
    "U32": [(0x3f803c10, 0x101), (0x3fa03c08, 0x122)],
    "U32-negB": [(0x3f803c10, 0x105), (0x3fa03c08, 0x208)],
    "S16x2.ISAT": [(0x3f803c10, 0x52310102), (0x3fa03c08, 0x65430204)],
    "U8x4.ISAT": [(0x3f803c10, 0xe20f0203), (0x3fa03c08, 0xf0730114)],
}


def vi_word(mode, a, b):
    if mode == "U32":
        return (a + b) & 0xffffffff
    if mode == "U32-negB":
        return (a - b) & 0xffffffff
    width = 16 if mode == "S16x2.ISAT" else 8
    mask = (1 << width) - 1
    result = 0
    for shift in range(0, 32, width):
        x, y = (a >> shift) & mask, (b >> shift) & mask
        if width == 16:
            x = x - 65536 if x >= 32768 else x
            y = y - 65536 if y >= 32768 else y
            total = max(-32768, min(32767, x + y))
        else:
            total = min(255, x + y)
        result |= (total & mask) << shift
    return result


def vi_inst(mode, dst, a, b):
    fmt, _, negate = mode.partition("-")
    return f"VIADD.{fmt} {dst}, {a}, {'-' if negate else ''}{b}"


def isolated_cases(template, reps):
    setup = PROLOGUE + [
        f"LDG.E.128 {{R24,R25,R26,R27}}, {ADDR}+0x20];[3:7:{{}}:1:1]",
        "NOP;[7:7:{3}:15:1]",
        f"MOV32I R25, 0x34000000;{SETTLE}",
        f"MOV32I R26, 0x3f800000;{SETTLE}",
        f"MOV32I R19, 0x1400;{SETTLE}",
        "MOV32I R40, 0x45404820;[7:7:{}:15:1]", "NOP;[7:7:{}:15:1]",
    ]
    for mode, vectors in VECTORS.items():
        reset_context()
        print("isolated", mode, flush=True)
        inputs = [(a, b, 0, 0) for a, b in vectors]
        peers = PARTNERS if mode == "U32" else ("IADD", "IADD3", "IMAD")
        for peer, direction in product(peers, ("in", "out")):
            op = OPS[peer].replace("R27", "R19")
            for slot in (("a", "b") if direction == "in" else ("a",)):
                if direction == "out":
                    inst = vi_inst(mode, "R40", "R24", "R27")
                    obs = op.format(dst="R50", src="R40")
                else:
                    inst = op.format(dst="R40", src="R24")
                    a, b = ("R40", "R27") if slot == "a" else ("R27", "R40")
                    obs = vi_inst(mode, "R50", a, b)
                expected = []
                for a, b in vectors:
                    if direction == "out":
                        raw = vi_word(mode, a, b)
                        late = (raw + 1) & 0xffffffff
                    else:
                        raw = a + 1
                        late = vi_word(mode, raw, b) if slot == "a" else vi_word(mode, b, raw)
                        from_ra = vi_word(mode, a, b) if slot == "a" else vi_word(mode, b, a)
                        assert from_ra != late
                    assert raw not in (a, b, 0x45404820)
                    expected.append((raw, late))
                for gap, coarse in product((1, 2, 3, 4, 5, 6, 8, 12), (False, True)):
                    lines = setup + [inst + ";[7:7:{}:1:1]"] + filler(gap, coarse)
                    lines += [obs + ";" + SETTLE, "NOP;[7:7:{}:15:1]", "NOP;[7:7:{}:15:1]",
                              obs.replace("R50", "R51") + ";" + SETTLE]
                    lines.extend(f"{STORE}+{4 * i}], R{r};{SETTLE}"
                                 for i, r in enumerate((50, 40, 51)))
                    hist = measure(template, lines, inputs, reps)
                    for rows, (raw, late) in zip(hist, expected):
                        if any((pr, ref) != (raw, late) or (gap >= 8 and early != late)
                               for early, pr, ref, _ in rows):
                            raise ValueError((mode, direction, peer, gap, slot, rows, raw, late))
                    yield dict(mode=mode, peer=peer, direction=direction, slot=slot, gap=gap,
                               coarse=coarse, inputs=vectors, expected=expected, hist=hist)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--isolated", action="store_true")
    p.add_argument("--reps", type=int, default=8)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.reps < 1:
        p.error("reps must be positive")
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas")
    if args.isolated:
        dataset = dict(gpu="RTX 5090", lanes=1, reps=args.reps,
                       columns=["early_observer", "settled_producer", "settled_observer", "launches"],
                       cases=list(isolated_cases(template, args.reps)))
    else:
        dataset = dict(gpu="RTX 5090", lanes=32, reps=args.reps, pairs_per_launch=256,
                       columns=["lane0_result", "loop_clocks", "failed_lane_mask", "launches"],
                       cases=list(chain_cases(template, args.reps)))
    args.output.write_bytes(gzip.compress(json.dumps(dataset, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
