"""Measure register FSEL RAW, throughput and leaf counters on a local sm_120."""
import argparse
import gzip
import json
import statistics
import tempfile
from pathlib import Path

from probe_b200_raw_recheck import context, module, per_lane_store, sample
from probe_alu_to_imad_raw import PROLOGUE, SETTLE, STORE, loop_program
from probe_fixed_raw_mio_return import native_template
from probe_scalar_raw_chain_recheck import MIXED

SEED = 0x3f921da3
DECOY = 0x40401123
START = "CS2R {R32,R33}, SR_CLOCKLO;[7:7:{}:8:1]"
END = "CS2R {R34,R35}, SR_CLOCKLO;[7:7:{}:8:1]"
LOOPS = 32


def mov(r, v):
    return f"MOV32I R{r}, {v:#x};{SETTLE}"


def select(dst, src, other, arm, neg, pred="P0"):
    value = ("-" if neg else "") + f"R{src}"
    args = f"{value}, R{other}" if arm == "Ra" else f"R{other}, {value}"
    return f"FSEL R{dst}, {args}, {pred}"


def readback(r):
    return [f"{STORE}], R{r};{SETTLE}", f"{STORE}+4], R32;{SETTLE}",
            f"{STORE}+8], R34;{SETTLE}"]


def run(shell, lines, reps):
    with module(shell, per_lane_store(lines)) as mod:
        return sample(mod, 32, reps, True)


def raw(shell, reps):
    for arm in ("Ra", "Rb"):
        cmp = "NE" if arm == "Ra" else "EQ"
        for pad in (0, 1):
            # Every destination starts with a distinct poison. The known seed
            # reaches the final register only by propagating along the chain.
            regs = list(range(40+pad, 64+pad, 2))
            other = 27 if not pad else 24
            setup = PROLOGUE + [mov(24, DECOY), mov(27, DECOY), mov(regs[0], SEED)]
            setup += [mov(r, 0x42001234+r) for r in regs[1:]]
            setup += [f"ISETP.{cmp}.AND P0, PT, R60, RZ, PT;[7:7:{{}}:13:1]"]
            for neg in (False, True):
                for gap in range(1, 9):
                    for y in (0, 1):
                        insts = [select(dst, src, other, arm, neg) + f";[7:7:{{}}:{gap}:{y}]"
                                 for src, dst in zip(regs, regs[1:])]
                        # Drain before observing: only RAW inside the FSEL chain is under test.
                        lines = setup + ["NOP;[7:7:{}:1:0]"]*pad + [START] + insts
                        hist = run(shell, lines + ["NOP;[7:7:{}:15:1]", END] + readback(regs[-1]), reps)
                        expected = SEED ^ (0x80000000 if neg else 0)
                        if gap == 8 and any(v != expected for v, dt, n in hist):
                            raise ValueError((arm, pad, neg, hist))
                        yield dict(arm=arm, pad=pad, neg=neg, gap=gap, y=y, expected=expected, hist=hist)


def rate(shell, reps):
    # Hot loop, constant iteration count; take a length difference to remove
    # the fixed branch, timestamp and drain cost. One warp, no reuse bits.
    for kind in ("independent", "dependent", "nop"):
        for n in (64, 128):
            setup = PROLOGUE + [mov(24, SEED), mov(27, DECOY), mov(40, SEED), mov(80, LOOPS),
                                f"ISETP.NE.AND P0, PT, R60, RZ, PT;[7:7:{{}}:13:1]"]
            for gap in ((1,) if kind != "dependent" else (4, 5)):
                if kind == "nop":
                    body = ["NOP;[7:7:{}:1:0]"] * n
                elif kind == "independent":
                    body = [select(40+i%8, 24, 27, "Ra", False) + ";[7:7:{}:1:0]" for i in range(n)]
                else:
                    body = [select(40, 40, 27, "Ra", True) + f";[7:7:{{}}:{gap}:0]"] * n
                lines = setup + [START, "#def_label(loop)"] + body + [
                    f"IADD32I R80, PT, R80, -0x1;{SETTLE}",
                    "ISETP.NE.AND P1, PT, R80, RZ, PT;[7:7:{}:13:1]",
                    "@P1 BRA #label(loop);[7:7:{}:5:1]", END] + readback(40)
                hist = run(shell, lines, reps)
                if (kind != "dependent" or gap >= 5) and any(v != SEED for v, dt, k in hist):
                    raise ValueError((kind, n, hist))
                clocks = statistics.median([dt for v, dt, k in hist for _ in range(k)])
                yield dict(kind=kind, unroll=n, loops=LOOPS, gap=gap, median_clocks=clocks, hist=hist)


def crossings(shell, reps):
    # Consumer advances the bit pattern by one per pair. FSEL must pass each
    # new word back intact. The reverse edge has stall 8 in loop_program.
    for arm in ("Ra", "Rb"):
        cmp = "NE" if arm == "Ra" else "EQ"
        prod = select(40, 50, 27, arm, False, "P2")
        setup = [mov(25, 0x34000000), mov(26, 0x3f800000), mov(27, DECOY),
                 f"ISETP.{cmp}.AND P2, PT, R60, RZ, PT;[7:7:{{}}:13:1]"]
        for name in ("IADD", "IADD3", "IMAD", "FFMA"):
            for independent in (False, True):
                cons = MIXED[name].format(dst="R50", src="R42" if independent else "R40")
                expected = SEED + (1 if independent else 256)
                for gap in range(1, 9):
                    hist = run(shell, loop_program(prod, cons, gap, SEED, setup, 0, loops=16), reps)
                    if (independent or gap == 8) and any(v != expected for v, dt, k in hist):
                        raise ValueError((arm, name, gap, hist))
                    yield dict(arm=arm, consumer=name, independent=independent, gap=gap,
                               expected=expected, hist=hist)


def counter_cases():
    yield 0, "ind", "P0", 1, 0
    for pred in ("P0", "PT"):
        for gap, y in ((1, 0), (1, 1), (2, 0), (2, 1), (4, 0), (5, 0)):
            yield 128, "ind", pred, gap, y
    yield 256, "ind", "P0", 1, 0
    for gap in (4, 5):
        yield 128, "dep", "P0", gap, 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    ap.add_argument("--reps", type=int, default=12)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--counter-sweep", action="store_true")
    args = ap.parse_args()
    if args.output is None and not args.counter_sweep:
        ap.error("--output or --counter-sweep required")
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), args.ptxas, padding_stores=128)
    with context():
        if args.counter_sweep:
            for count, mode, pred, gap, y in counter_cases():
                lines = PROLOGUE + [mov(24, SEED), mov(27, DECOY), mov(40, SEED),
                                    "ISETP.NE.AND P0, PT, R60, RZ, PT;[7:7:{}:13:1]", START]
                for i in range(count):
                    op = (select(40, 40, 27, "Ra", True, pred) if mode == "dep" else
                          select(40+i%8, 24, 27, "Ra", False, pred))
                    lines.append(f"{op};[7:7:{{}}:{gap}:{y}]")
                hist = run(shell, lines + [END] + readback(40), 1)
                assert all(v == SEED for v, dt, n in hist)
                print(count, mode, pred, gap, y, flush=True)
            return
        result = dict(gpu="RTX 5090", reps=args.reps, raw=list(raw(shell, args.reps)),
                      rate=list(rate(shell, args.reps)), crossings=list(crossings(shell, args.reps)))
        args.output.write_bytes(gzip.compress(json.dumps(result).encode(), mtime=0))


if __name__ == "__main__":
    main()
