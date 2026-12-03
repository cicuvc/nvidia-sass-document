"""Directed register RAW and independent select/LOP3 mixes on GB202."""

import argparse
import gzip
import json
import tempfile
from collections import Counter
from itertools import product, permutations
from pathlib import Path

from probe_alu_to_imad_raw import PROLOGUE, SETTLE
from probe_b200_raw_recheck import context, module, per_lane_store, sample
from probe_fixed_raw_mio_return import native_template
from probe_fsel_raw_rate import DECOY, SEED, START, END, mov, readback, run

OPS = ("FSEL", "SEL", "LOP3")
SLOTS = {"FSEL": "ab", "SEL": "ab", "LOP3": "abc"}
MASK = 0x104251
EXTRA = 0x216024
PAIRS = 5
GAPS = (1, 2, 3, 4, 5, 6, 8)


def operation(op, slot, dst, src, pred, other, full, negate=False):
    if op != "LOP3":
        carried = ("-" if negate else "") + f"R{src}"
        a, b = (carried, f"R{other}") if slot == "a" else (f"R{other}", carried)
        return f"{op} R{dst}, {a}, {b}, {pred}"
    # XOR changes the carried bits. RZ removes the third bank read for the
    # baseline; the full form retains a third, nonzero register operand.
    args = [f"R{other}", "R28" if full else "RZ"]
    args.insert("abc".index(slot), f"R{src}")
    return f"LOP3.LUT R{dst}, {', '.join(args)}, 0x96"


def predicate(slot, pred):
    cmp = "EQ" if slot == "b" else "NE"
    return f"ISETP.{cmp}.AND {pred}, PT, R60, RZ, PT;[7:7:{{}}:13:1]"


def raw(shell, reps, negate=False):
    for p, q in product(OPS, repeat=2):
        if negate and (p, q) != ("FSEL", "LOP3"):
            continue
        for a, b in product(SLOTS[p], SLOTS[q]):
            for layout in (0, 1):
                regs = list(range(40 + layout, 62 + layout, 2))
                other = 27 if layout == 0 else 24
                seed = SEED + layout
                pre = PROLOGUE + [
                    mov(other, MASK),
                    mov(28, EXTRA),
                    mov(regs[0], seed),
                    mov(66 + layout, DECOY),
                    predicate(a, "P0"),
                    predicate(b, "P1"),
                ]
                pre += [mov(r, 0x42310000 + r) for r in regs[1:]]
                pre += ["NOP;[7:7:{}:1:0]"] * layout
                forms = (False, True) if "LOP3" in (p, q) else (False,)
                for full in forms:
                    flip = MASK ^ (EXTRA if full else 0)
                    for gap in GAPS:
                        # Also break the forward edge at the tightest gap to
                        # validate the consumer independently of its producer.
                        for independent in (False, True) if gap == 1 else (False,):
                            for y in (0, 1):
                                lines = pre + [START]
                                for i in range(PAIRS):
                                    mid, dst = regs[2 * i + 1 : 2 * i + 3]
                                    left = operation(
                                        p, a, mid, regs[2 * i], "P0", other, full, negate
                                    )
                                    right = operation(
                                        q,
                                        b,
                                        dst,
                                        66 + layout if independent else mid,
                                        "P1",
                                        other,
                                        full,
                                    )
                                    lines += [f"{left};[7:7:{{}}:{gap}:{y}]", f"{right};{SETTLE}"]
                                expected = DECOY if independent else seed
                                if negate and not independent:
                                    expected ^= 0x80000000  # PAIRS is odd
                                if not independent and p == "LOP3":
                                    expected ^= flip
                                if q == "LOP3":
                                    expected ^= flip
                                with module(
                                    shell, per_lane_store(lines + [END] + readback(regs[-1]))
                                ) as mod:
                                    samples = sample(mod, 32, reps, False, count_lanes=True)
                                counts = Counter()
                                for v, start, end, n in samples:
                                    counts[v, (end - start) & 0xFFFFFFFF] += n
                                hist = [[v, dt, n] for (v, dt), n in sorted(counts.items())]
                                if any(not 0 < dt < 1000000 for v, dt, n in hist):
                                    raise ValueError(("clock", p, q, hist))
                                if (independent or gap == 8) and any(
                                    v != expected for v, t, n in hist
                                ):
                                    raise ValueError((p, q, a, b, full, gap, independent, hist))
                                yield dict(
                                    p=p,
                                    q=q,
                                    pslot=a,
                                    qslot=b,
                                    negate=negate,
                                    layout=layout,
                                    full=full,
                                    independent=independent,
                                    gap=gap,
                                    y=y,
                                    expected=expected,
                                    hist=hist,
                                )


def patterns():
    yield ("NOP",)
    for op in OPS:
        yield (op,)
    for a, b in permutations(OPS, 2):
        yield a, b
        yield a, a, a, b


def rate_program(pattern, n, full=False, lut=0x96, reuse=False, loop=True):
    # Disjoint rotating destinations and immutable inputs. R24/R27 occupy
    # opposite banks; full RRR adds R28 in R24's bank.
    setup = PROLOGUE + [
        mov(24, SEED),
        mov(27, MASK),
        mov(28, EXTRA),
        mov(40, SEED),
        mov(80, 16),
        predicate("a", "P0"),
    ]
    lines = setup + (["#def_label(loop)"] if loop else []) + [START]
    for i in range(n):
        op = pattern[i % len(pattern)]
        if op == "NOP":
            inst = "NOP"
        else:
            inst = operation(op, "a", 40 + i % 8, 24, "P0", 27, full)
            if op == "LOP3" and lut != 0x96:
                inst = inst.replace("0x96", hex(lut))
        sched = "[7:7:{}:1:0:7]" if op == "LOP3" and reuse else "[7:7:{}:1:0]"
        lines.append(f"{inst};{sched}")
    lines += [END]
    if loop:
        lines += [
            f"IADD32I R80, PT, R80, -0x1;{SETTLE}",
            "ISETP.NE.AND P6, PT, R80, RZ, PT;[7:7:{}:13:1]",
            "@P6 BRA #label(loop);[7:7:{}:5:1]",
        ]
    # R40 is written by pattern[0] on every pass (period divides eight).
    expected = SEED
    if n and pattern[0] == "LOP3":
        c = EXTRA if full else 0
        expected = SEED ^ MASK ^ c if lut == 0x96 else ((SEED & MASK) | (~SEED & c))
    return lines + readback(40), expected


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--counters", action="store_true")
    ap.add_argument("--reps", type=int, default=8)
    ap.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    args = ap.parse_args()
    if not args.counters and not args.output:
        ap.error("--output or --counters required")
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), args.ptxas, padding_stores=128)
    with context():
        rates = []
        for pattern in patterns():
            modes = [(False, 0x96, False)]
            if "LOP3" in pattern:
                modes += [(True, 0x96, False), (True, 0x96, True), (True, 0xCA, False)]
            if args.counters:
                modes = modes[:1]
            for full, lut, reuse in modes:
                for n in (128,) if args.counters else (64, 128):
                    lines, expected = rate_program(pattern, n, full, lut, reuse, not args.counters)
                    hist = run(shell, lines, 1 if args.counters else args.reps)
                    if any(v != expected for v, t, k in hist):
                        raise ValueError((pattern, full, lut, reuse, n, expected, hist))
                    rates.append(
                        dict(pattern=pattern, full=full, lut=lut, reuse=reuse, length=n, hist=hist)
                    )
        if not args.counters:
            rows = list(raw(shell, args.reps))
            rows.extend(raw(shell, args.reps, negate=True))
            result = dict(gpu="RTX 5090", reps=args.reps, raw=rows, rates=rates)
            args.output.write_bytes(gzip.compress(json.dumps(result).encode(), mtime=0))


if __name__ == "__main__":
    main()
