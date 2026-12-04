#!/usr/bin/env python3
"""Can a younger, independently enabled burst change an older fixed pair on GB202?"""
import argparse
from collections import Counter
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import random
import struct
import tempfile

from probe_fixed_raw_mio_return import checked_module, load_image, native_template
from probe_fixed_reader_war import ONE, TWO, PACKED_ONE, TENSOR

ROW = struct.Struct("<8I")
SELECT_INPUT = 0x41234567
XOR_MASK = 0x00104251
F16, F17, F18 = struct.unpack("<3I", struct.pack("<3f", 16, 17, 18))


def program(kind, word, gap, traffic, bank, placement, alias, backlog, lead):
    # Select a C source for WAR or the corresponding fragment destination for WAW.
    target = (24 if kind == "war" else 40) + word
    writer = target if alias else 48 + target % 2
    parity = (target % 2) ^ (bank == "opposite")
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "LDC R12, c[0x0][0x388];[2:7:{}:5:1]",
        "S2R R4, SR_TID.X;[3:7:{}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{1,3}:8:0]",
        "ISETP.NE.AND P0, PT, R12, RZ, PT;[7:7:{2}:13:1]",
    ]
    initial = {r: PACKED_ONE for r in (16, 17, 18, 19, 20, 21)}
    initial.update(dict.fromkeys((24, 25, 26, 27, 52, 53, 54, 55), ONE))
    initial.update(dict.fromkeys((40, 41, 42, 43, 48, 49), 0))
    initial[target] = 0
    last = 74 + parity
    initial[last] = 0
    mid = 44 + word
    if kind == "raw":
        initial.update({mid: 0x40800000, 56: SELECT_INPUT, 57: XOR_MASK, 58: SELECT_INPUT ^ 0x80000000})
    for r, v in initial.items():
        lines.append(f"MOV32I R{r}, {v:#x};[7:7:{{}}:8:0]")
    lines.append("NOP;[7:7:{0}:8:0]")
    burst = []
    for i in range(8):
        rd = 60 + 2 * i + parity
        if traffic == "ffma":
            op = f"FFMA R{rd}, R52, R53, RZ;[7:7:{{}}:1:0:7]"
        elif traffic == "read":
            op = f"FADD R{rd}, R{52 + parity}, R{54 + parity};[7:7:{{}}:1:0:0]"
        elif traffic == "sel":
            op = f"FSEL R{rd}, R52, R53, PT;[7:7:{{}}:1:0]"
        else:
            op = f"SHFL.IDX PT, R{rd}, R52, RZ, 0x1f;[5:7:{{}}:1:0]"
        burst.append("@P0 " + op)
    if backlog:
        # Warm both 32-byte sectors before twelve distinct words/results. Keep these
        # registers disjoint from the measured pair and from the younger burst.
        lines += ["LDG.E R84, desc[{UR4,UR5}][{R2,R3}+0x800];[4:7:{}:4:0]",
                  "LDG.E R85, desc[{UR4,UR5}][{R2,R3}+0x820];[4:7:{}:4:0]",
                  "NOP;[7:7:{4}:8:0]"]
        for i in range(12):
            rd = 90 + 2 * i + target % 2
            lines.append(f"LDG.E R{rd}, desc[{{UR4,UR5}}][{{R2,R3}}+{2048 + 4*i}];[4:7:{{}}:1:0]")
    for offset in range(0, lead, 7):
        lines.append(f"NOP;[7:7:{{}}:{min(7, lead - offset)}:0]")
    if placement == "preclock":
        lines.extend(burst)
    clock_stall = 1 if placement == "preclock" else 5
    lines.append(f"CS2R {{R32,R33}}, SR_CLOCKLO;[7:7:{{}}:{clock_stall}:0]")
    if placement == "before":
        lines.extend(burst)
    producer = f"FSEL R{mid}, -R56, R52, PT" if kind == "raw" else TENSOR
    lines.append(producer + f";[7:7:{{}}:{min(gap, 7)}:0]")
    remaining = gap - 7
    while remaining > 0:
        step = min(remaining, 7)
        lines.append(f"NOP;[7:7:{{}}:{step}:0]")
        remaining -= step
    if kind == "raw":
        reader = mid if alias else 58
        writer = target
        lines.append(f"LOP3.LUT R{target}, R{reader}, R57, RZ, 0x96;[7:7:{{}}:1:0]")
    else:
        lines.append(f"MOV32I R{writer}, {TWO:#x};[7:7:{{}}:1:0]")
    if placement in ("marked", "preclock"):
        lines.append("CS2R {R36,R37}, SR_CLOCKLO;[7:7:{}:1:0]")
    if placement == "late":
        lines += ["NOP;[7:7:{}:8:0]"] * 8
    if placement not in ("before", "preclock"):
        lines.extend(burst)
    lines.append("CS2R {R34,R35}, SR_CLOCKLO;[7:7:{}:5:0]")
    if backlog:
        lines.append("CS2R {R38,R39}, SR_CLOCKLO;[7:7:{4}:5:0]")
    lines += ["NOP;[7:7:{5}:8:0]"] + ["NOP;[7:7:{}:8:0]"] * 24
    # Preserve the four-word result block, the final writer, and a burst witness.
    addr = "desc[{UR4,UR5}][{R8,R9}"
    lines.append(f"STG.E.128.STRONG.GPU {addr}], {{R40,R41,R42,R43}};[7:7:{{}}:8:0]")
    for r, off in ((mid if kind == "raw" else writer, 16), (last, 20)):
        lines.append(f"STG.E.STRONG.GPU {addr}+{off}], R{r};[7:7:{{}}:8:0]")
    # Store intervals, including the prefix marker for the marked placement.
    for r, off in ((36 if placement in ("marked", "preclock") else 32, 24), (34, 28)):
        lines.append(f"IADD3 R10, R{r}, -R32, RZ;[7:7:{{}}:8:0]")
        lines.append(f"STG.E.STRONG.GPU {addr}+{off}], R10;[7:7:{{}}:8:0]")
    if backlog:
        lines.append("IADD3 R10, R38, -R34, RZ;[7:7:{}:8:0]")
        lines.append(f"STG.E.STRONG.GPU {addr}+1024], R10;[7:7:{{}}:8:0]")
        for i in range(12):
            rd = 90 + 2 * i + target % 2
            lines.append(f"STG.E.STRONG.GPU {addr}+{3072+1024*i}], R{rd};[7:7:{{}}:8:0]")
    return lines


def measure(template, case, reps, rng):
    kind, word, gap, traffic, bank, placement, alias, backlog, lead = case
    image = load_image(template, program(*case))
    mod = checked_module(image)
    size = 32 * ROW.size
    buf = mod.devmem_alloc(15 * size if backlog else size)
    hist = Counter()
    try:
        if backlog:
            mod.device_write(buf + 2048, struct.pack("<12I", *range(101, 113)))
        for i in range(reps + 1):
            arms = [0, 1]
            rng.shuffle(arms)
            for active in arms:
                mod.device_write(buf, b'\xa5' * size)
                if backlog:
                    mod.devmem_set(buf + 1024, 0xffffffff, 256)
                    mod.devmem_set(buf + 3072, 0xffffffff, 12 * 256)
                mod.launch("rfprobe", grid=(1,), block=(32,), args=[buf, active])
                mod.synchronize()
                rows = set(ROW.iter_unpack(mod.device_read(buf, size)))
                if len(rows) != 1:
                    raise ValueError((case, "lanes disagree", rows))
                *frag, writer, witness, prefix, span = rows.pop()
                observed = frag.pop(word)
                expected_rest = [0] * 3 if kind == "raw" else [F17] * 3
                if kind == "raw":
                    expected_writer = SELECT_INPUT ^ 0x80000000
                    # Keep every premature RAW bit pattern in the histogram.
                    valid_word = alias or observed == (expected_writer ^ XOR_MASK)
                elif kind == "war":
                    valid_word = observed in ((F16, F18) if alias else (F16,))
                    expected_writer = TWO
                else:
                    valid_word = observed in ((F17, TWO) if alias else (F17,))
                    expected_writer = observed if alias else TWO
                expected_witness = (TWO if traffic == "read" else ONE) if active else 0
                if (frag != expected_rest or not valid_word or writer != expected_writer
                        or witness != expected_witness or not 0 <= prefix <= span < 2**31):
                    raise ValueError((case, active, frag, observed, writer, witness, prefix, span))
                sample = (active, observed, prefix, span)
                if backlog:
                    extra = mod.device_read(buf + 1024, 14 * size)
                    tail, = {struct.unpack_from("<I", extra, lane * 32)[0] for lane in range(32)}
                    if tail >= 2**31:
                        raise ValueError(("LDG wait timestamp", tail))
                    for j in range(12):
                        if any(struct.unpack_from("<I", extra, (2 + j) * size + lane * 32)[0] != 101 + j
                               for lane in range(32)):
                            raise ValueError(("LDG payload", j))
                    sample += (tail,)
                if i:
                    hist[sample] += 1
    finally:
        mod.devmem_free(buf)
    return dict(zip(("kind", "word", "gap", "traffic", "bank", "placement", "alias", "backlog", "lead"), case),
                cubin_sha256=hashlib.sha256(image).hexdigest(),
                hist=[[*key, n] for key, n in sorted(hist.items())])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kind", choices=("war", "waw", "raw"), required=True)
    p.add_argument("--words", type=int, choices=range(4), nargs="+", default=[2, 3])
    p.add_argument("--gaps", type=int, nargs="+", required=True)
    p.add_argument("--traffic", choices=("read", "ffma", "shfl", "sel"), nargs="+", default=["ffma"])
    p.add_argument("--banks", choices=("same", "opposite"), nargs="+", default=["same"])
    p.add_argument("--placements", choices=("after", "marked", "before", "preclock", "late"), nargs="+", default=["after"])
    p.add_argument("--alias", type=int, nargs="+", choices=(0, 1), default=[0, 1])
    p.add_argument("--reps", type=int, default=80)
    p.add_argument("--backlog", action="store_true", help="preload twelve same-bank LDG returns and time their drain")
    p.add_argument("--lead", type=int, nargs="+", default=[0], help="nominal spacing inserted after the LDG backlog")
    p.add_argument("--seed", type=int, default=20261203)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if min(args.gaps) < 1 or args.reps < 1:
        p.error("gaps and reps must be positive")
    if min(args.lead) < 0 or (any(args.lead) and not args.backlog):
        p.error("a positive lead requires the LDG backlog")
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas", live_regs=120 if args.backlog else 90)
    rng = random.Random(args.seed)
    cases = list(itertools.product([args.kind], args.words, args.gaps, args.traffic,
                                   args.banks, args.placements, args.alias, [args.backlog], args.lead))
    rng.shuffle(cases)
    results = [measure(template, case, args.reps, rng) for case in cases]
    columns = ["active", "fragment_word_bits", "prefix_clocks", "total_clocks"]
    if args.backlog:
        columns.append("ldg_wait_after_end")
    payload = dict(columns=columns + ["launches"],
                   seed=args.seed, reps_per_arm=args.reps, results=results)
    args.output.write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
