"""GB202: time fixed RF reads alongside scoreboarded SHFL source collection."""

import argparse
from collections import Counter
import gzip
import itertools
import json
from pathlib import Path
import random
import struct
import tempfile

from probe_fixed_raw_mio_return import checked_module, load_image, native_template


def clock(reg, req=""):
    return f"CS2R {{R{reg},R{reg + 1}}}, SR_CLOCKLO;[7:7:{{{req}}}:1:0]"


def ffma(index, bank, holes):
    b = bank ^ bool(holes and (index + 1) % holes == 0)
    regs = [64 + 2 * ((3 * index + slot) % 8) + b for slot in range(3)]
    return f"FFMA RZ, R{regs[0]}, R{regs[1]}, R{regs[2]};[7:7:{{}}:1:0:0]"


def program(count, requests, bank, relative, holes, spacing, sources):
    # Even/odd registers carry identical words. SHFL read bank changes only
    # the three source indices. Rd and the fixed stream stay put.
    source_bank = bank ^ (relative == "opposite")
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x40, {R2,R3};[7:7:{1,2}:8:0]",
    ]
    for j in range(8):
        for b in range(2):
            for base, val in ((12, 0x41500000 + j), (28, 0), (44, 31), (64, 0x3f800000 + j)):
                rd = base + 2 * j + b
                if base == 12:
                    # IDX selects lane 0; other lanes carry different words.
                    lines.append(f"IADD3 R{rd}, R4, {val:#x}, RZ;[7:7:{{}}:6:0]")
                else:
                    lines.append(f"MOV32I R{rd}, {val:#x};[7:7:{{}}:6:0]")
    lines.append("NOP;[7:7:{0}:8:0]")
    lines.append(clock(96))
    for j in range(requests):
        lines.extend(ffma(i, bank, holes) for i in range(spacing * j, spacing * (j + 1)))
        offset = 2 * (j % 8) + source_bank
        a = f"R{12 + offset}" if sources >= 1 else "RZ"
        b = f"R{28 + offset}" if sources >= 2 else "RZ"
        c = f"R{44 + offset}" if sources == 3 else "RZ"
        lines.append(f"SHFL.IDX PT, R{80 + j}, {a}, {b}, {c};[4:5:{{}}:1:0]")
    lines.append(clock(98))
    tail_start = requests * spacing
    lines.extend(ffma(i, bank, holes) for i in range(tail_start, tail_start + count))
    lines += [clock(100), clock(102, "5"), "NOP;[7:7:{4}:8:0]"]
    addr = "desc[{UR4,UR5}][{R8,R9}"
    for i, reg in enumerate([96, 98, 100, 102, *range(80, 80 + requests)]):
        lines.append(f"STG.E.STRONG.GPU {addr}+{4 * i}], R{reg};[7:7:{{}}:8:0]")
    return lines


def run(template, case, reps):
    count, requests, bank, relative, holes, spacing, sources = case
    mod = checked_module(load_image(template, program(*case)))
    size = 32 * 64
    out = mod.devmem_alloc(size)
    row = struct.Struct("<" + "I" * (4 + requests))
    expected = [(0x41500000 + j % 8) if sources else 0 for j in range(requests)]
    hist = Counter()
    try:
        for i in range(reps + 1):
            mod.devmem_set(out, 0xa5a5a5a5, size // 4)
            mod.launch("rfprobe", grid=(1,), block=(32,), args=[out, 0])
            mod.synchronize()
            data = mod.device_read(out, size)
            (words,) = {row.unpack_from(data, lane * 64) for lane in range(32)}
            if list(words[4:]) != expected:
                raise ValueError((case, words))
            spans = tuple((b - a) % (2**32) for a, b in zip(words[:3], words[1:4]))
            if not all(0 < span < 2**31 for span in spans):
                raise ValueError((case, spans))
            if i:
                hist[spans] += 1
    finally:
        mod.devmem_free(out)
    return dict(
        count=count, requests=requests, bank=bank, relative=relative,
        holes=holes, spacing=spacing, sources=sources,
        hist=[[*spans, n] for spans, n in sorted(hist.items())],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--counts", nargs="+", type=int, required=True)
    p.add_argument("--requests", nargs="+", type=int, default=[0, 8])
    p.add_argument("--banks", nargs="+", type=int, choices=(0, 1), default=[0, 1])
    p.add_argument("--holes", nargs="+", type=int, default=[0],
                   help="move every H-th FFMA to the other bank; 0 keeps all on one bank")
    p.add_argument("--spacing", nargs="+", type=int, default=[0],
                   help="fixed reads inserted immediately before each SHFL")
    p.add_argument("--sources", nargs="+", type=int, choices=range(4), default=[3])
    p.add_argument("--reps", type=int, default=48)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if min(args.counts + args.requests + args.holes + args.spacing) < 0 or max(args.requests) > 12 or args.reps < 1:
        p.error("need nonnegative counts, at most 12 SHFLs, and positive reps")
    with tempfile.TemporaryDirectory() as tmp:
        padding = max(args.counts) + max(args.spacing) * max(args.requests) + 64
        template = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas",
                                   live_regs=110, padding_stores=padding)
    cases = list(itertools.product(
        args.counts, args.requests, args.banks, ("same", "opposite"),
        args.holes, args.spacing, args.sources,
    ))
    random.Random(5090).shuffle(cases)
    results = [run(template, c, args.reps) for c in cases]
    payload = dict(
        gpu="RTX 5090", reps=args.reps,
        hist_columns=["SHFL_prefix", "fixed_body", "source_wait_tail", "launches"],
        results=results,
    )
    args.output.write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
