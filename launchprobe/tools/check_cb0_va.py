#!/usr/bin/env python3
"""Compare CB0 and inline DMA VAs offline for sm_120 multilaunch 1 traces.

Pass one NVTRACE_DUMP_DIR per process. Expect warmup + one launch in
separate segments. No CUDA calls, address dereferences or command writes.
"""
import argparse
from pathlib import Path

from parse_seg import parse


# NVCEC0_QMDV05_00_CONSTANT_BUFFER_ADDR_{LOWER,UPPER}_SHIFTED6
HIGH_MASK = (1 << 19) - 1


def samples(directory):
    for path in sorted(directory.glob("nvtrace-seg-*-????.bin")):
        records = parse(path.read_bytes(), {})
        # Match the DMA pair by method sequence and payload lengths only.
        # In particular, don't use the candidate VA to select a QMD.
        for i, rec in enumerate(records):
            if rec["mthd"] != 0x1b4 or rec["cnt"] != 224 or i < 3:
                continue
            dma = records[i-3:i+5]
            if [(r["mthd"], r["cnt"]) for r in dma] != [
                (0x188, 2), (0x180, 2), (0x1b0, 1), (0x1b4, 224),
                (0x188, 2), (0x180, 2), (0x1b0, 1), (0x1b4, 6),
            ]:
                continue
            if dma[1]["data"] != (896, 1) or dma[5]["data"] != (24, 1):
                continue
            # 615.71.10 emits two setup QMDs before the DMAs.
            qmds = [r["data"][2:] for r in records[i+5:]
                    if r["subch"] == rec["subch"] and r["mthd"] == 0x318
                    and r["cnt"] == 98 and len(r["data"]) == 98]
            if len(qmds) != 1:
                raise ValueError(f"{path}: expected one subsequent QMD, got {len(qmds)}")
            base, params = [(r["data"][0] << 32) | r["data"][1] for r in dma[::4]]
            words = rec["data"]
            begin = words[0x348//4] | (words[0x34c//4] << 32)
            end = words[0x350//4] | (words[0x354//4] << 32)
            if (params, begin, end) != (base + 896, base + 896, base + 920):
                raise ValueError(f"{path}: inconsistent parameter DMA / bounds")
            qmd = qmds[0]
            if (qmd[0x38//4] >> 16) & 0xff != 0x50 or not (qmd[0xe8//4] & 1):
                raise ValueError(f"{path}: expected QMD 5.0 with CB0 valid")
            lo, hi = qmd[0xa8//4:0xb0//4]
            if (hi >> 19) << 4 != (end - base + 15) & ~15:
                raise ValueError(f"{path}: CB0 size disagrees with aligned payload")
            yield path.name, base, lo, hi


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dirs", nargs="+", type=Path)
    args = ap.parse_args()
    rows = []
    print("segment,dma_base,qmd_a8,qmd_ac,decoded")
    for directory in args.dirs:
        pair = list(samples(directory))
        if len(pair) != 2:
            ap.error(f"{directory}: expected two launches, got {len(pair)}")
        for name, base, lo, hi in pair:
            decoded = ((hi & HIGH_MASK) << 38) | (lo << 6)
            print(f"{name},{base:#x},{lo:#010x},{hi:#010x},{decoded:#x}")
            rows.append((base, lo, hi, decoded))
    high = {hi & HIGH_MASK for _, _, hi, _ in rows}
    full = sum(base == va for base, _, _, va in rows)
    low = sum(base == lo << 6 for base, lo, _, _ in rows)
    fixed = sum(base == (0x1fe << 38 | lo << 6) for base, lo, _, _ in rows)
    print(f"n={len(rows)} matched={full} low_only={low} fixed_1fe={fixed} "
          f"high={','.join(map(hex, sorted(high)))}")
    if full != len(rows):
        raise SystemExit("CB0 address mismatch")
    if len(high) == 1:
        raise SystemExit("Inconclusive: high field did not vary across processes")


if __name__ == "__main__":
    main()
