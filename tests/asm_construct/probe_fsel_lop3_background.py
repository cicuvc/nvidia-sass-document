"""GB202 FSEL -> LOP3 forwarding with timestamped, register-writing background warps."""

import argparse
import ctypes
import gzip
import json
import struct
import tempfile
from collections import Counter
from itertools import product
from pathlib import Path

from assembler.runner import _check
from probe_alu_to_imad_raw import STORE
from probe_b200_raw_recheck import context, driver, module
from probe_fixed_raw_mio_return import native_template
from probe_select_lop3 import (
    END,
    MASK,
    PAIRS,
    PROLOGUE,
    SEED,
    SETTLE,
    START,
    mov,
    operation,
    predicate,
)

PLACES = {"solo": (), "other": (1,), "same": (4,), "same3": (4, 8, 12)}
STRIDE = 128
THREADS = 416
MARKS = list(range(8, 24, 2))
BG_WORDS = (0x41234567, 0x0A02684B, 0x00A94035)
GUARD = 0xA5A5A5A5


def program(place, bg, a, b, negate, gap, layout, y, bg_y, lead=None):
    active = PLACES[place]
    regs = list(range(40 + layout, 62 + layout, 2))
    other = 27 if layout == 0 else 24
    lines = PROLOGUE + [
        mov(40, SEED),
        mov(other, MASK),
        mov(regs[0], SEED + layout),
        predicate(a, "P0"),
    ]
    lines += [mov(r, 0x42310000 + r) for r in regs[1:]]
    lines += [mov(36 + i, v) for i, v in enumerate(BG_WORDS)]
    lines += [
        "S2R R70, SR_TID.X;[5:7:{}:1:1]",
        "SHR R74, R70, 0x5;[7:7:{5}:8:1]",
        "IMAD.WIDE.U32 {R72,R73}, R70, 0x80, {R6,R7};[7:7:{}:8:1]",
        "ISETP.EQ.AND P1, PT, R74, RZ, PT;[7:7:{}:13:1]",
    ]
    # Keep victim PC identical within a layout, even when no backgrounds are active.
    actors = list(active) + [255] * (3 - len(active))
    for i, w in enumerate(actors):
        suffix = "AND" if i == 0 else "OR"
        pred = "PT" if i == 0 else "P2"
        lines.append(f"ISETP.EQ.{suffix} P2, PT, R74, {w}, {pred};[7:7:{{}}:13:1]")
    lines += [
        "BAR.SYNC 0;[7:7:{}:5:1]",
        "@P2 BRA #label(bg);[7:7:{}:5:1]",
        "@!P1 BRA #label(done);[7:7:{}:5:1]",
    ]
    lines += ["NOP;[7:7:{}:12:1]"] * 5 + ["NOP;[7:7:{}:1:0]"] * layout + [START]
    for i in range(PAIRS):
        src, mid, dst = regs[2 * i : 2 * i + 3]
        producer = operation("FSEL", a, mid, src, "P0", other, False, negate)
        lines.append(f"{producer};[7:7:{{}}:{gap if lead is None else lead}:{y}]")
        if lead is not None:
            filler = {
                "nop": "NOP",
                "lop3": "LOP3.LUT R64, R36, R37, RZ, 0x96",
                "fsel": "FSEL R64, R36, R37, PT",
            }[bg]
            lines.append(f"{filler};[7:7:{{}}:{gap - lead}:0]")
        lines.append(operation("LOP3", b, dst, mid, "PT", other, False) + f";{SETTLE}")
    store = STORE.replace("{R6,R7}", "{R72,R73}")

    def save(reg, off):
        return f"{store}+{off}], R{reg};{SETTLE}"

    lines += [END, save(32, 0), save(34, 4)]
    lines += [save(r, 8 + 4 * i) for i, r in enumerate(regs[2::2])]
    lines += ["BRA #label(done);[7:7:{}:5:1]", "#def_label(bg)", START]
    for i in range(192):
        if i in range(16, 129, 16):
            r = MARKS[i // 16 - 1]
            lines.append(f"CS2R {{R{r},R{r + 1}}}, SR_CLOCKLO;[7:7:{{}}:1:1]")
        dst = 40 + 2 * (i % 8)
        if bg == "lop3":
            op = f"LOP3.LUT R{dst}, R36, R37, R38, 0x96"
        elif bg == "fsel":
            op = f"FSEL R{dst}, R36, R37, PT"
        else:
            op = "NOP"
        lines.append(f"{op};[7:7:{{}}:1:{bg_y}]")
    lines += [END, save(32, 0), save(34, 4), save(40, 28)] + [
        save(r, 32 + 4 * i) for i, r in enumerate(MARKS)
    ]
    return lines + ["#def_label(done)"]


def run(fn, buf, host, case, reps):
    place, bg, a, b, neg, gap, layout, y, bg_y = case
    actors = PLACES[place]
    seed = SEED + layout
    wanted = []
    word = seed
    for i in range(PAIRS):
        word ^= MASK ^ (0x80000000 if neg else 0)
        wanted.append(word)
    bg_val = BG_WORDS[0] ^ BG_WORDS[1] ^ BG_WORDS[2] if bg == "lop3" else BG_WORDS[0]
    if bg == "nop":
        bg_val = SEED
    api = driver()
    arg = ctypes.c_uint32(0)
    params = (ctypes.c_void_p * 2)(ctypes.addressof(buf), ctypes.addressof(arg))
    samples = []
    for rep in range(reps + 1):
        ctypes.memset(host, 0xA5, len(host))
        _check(api.cuMemcpyHtoD_v2(buf, host, len(host)))
        _check(api.cuLaunchKernel(fn, 1, 1, 1, THREADS, 1, 1, 0, None, params, None))
        _check(api.cuCtxSynchronize())
        _check(api.cuMemcpyDtoH_v2(host, buf, len(host)))
        vrows = [struct.unpack_from("<7I", host, lane * STRIDE) for lane in range(32)]
        ((vstart, vend),) = {row[:2] for row in vrows}
        duration = (vend - vstart) & 0xFFFFFFFF
        assert 0 < duration < 10000
        # A bit marks an incorrect stored result at that pair in the chain.
        failures = Counter(
            sum(1 << i for i, (got, expected) in enumerate(zip(row[2:], wanted)) if got != expected)
            for row in vrows
        )
        windows = []
        for w in actors:
            (row,) = {
                struct.unpack_from("<17I", host, (w * 32 + lane) * STRIDE) for lane in range(32)
            }
            start, end, *_ = row
            assert row[-1] == GUARD
            assert row[7] == bg_val, (case, row, bg_val)
            times = [((t - vstart + 2**31) % 2**32) - 2**31 for t in (start, *row[8:16], end)]
            assert times == sorted(times) and times[-1] > times[0], (case, times)
            windows.append(times)
        # Validate that unused warps skipped all stores and actor/victim records are disjoint.
        for w in range(1, 13):
            if w not in actors:
                assert struct.unpack_from("<I", host, w * 32 * STRIDE)[0] == GUARD
        if gap == 8 and failures != {0: 32}:
            raise ValueError((case, failures, windows, duration))
        if rep:
            samples.append([duration, windows, sorted(failures.items())])
    return samples


def cases():
    for a, b in (("a", "a"), ("b", "b"), ("a", "b")):
        for gap, neg, layout, y in product((3, 4, 5, 8), (False, True), (0, 1), (0, 1)):
            for place in PLACES:
                choices = (
                    (("nop", 1),)
                    if place == "solo"
                    else (("nop", 1), ("lop3", 1), ("fsel", 1), ("lop3", 0), ("fsel", 0))
                )
                for bg, bg_y in choices:
                    yield place, bg, a, b, neg, gap, layout, y, bg_y


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--reps", type=int, default=12)
    ap.add_argument(
        "--interpose", action="store_true", help="place a same-warp filler in a fixed nominal gap"
    )
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas", padding_stores=256)
    rows = []
    with context():
        api = driver()
        buf = ctypes.c_uint64()
        host = (ctypes.c_ubyte * (THREADS * STRIDE))()
        _check(api.cuMemAlloc_v2(ctypes.byref(buf), len(host)))
        try:
            selected = cases()
            if args.interpose:
                selected = (
                    ("solo", bg, a, a, neg, gap, layout, 0, 0, lead)
                    for bg, a, neg, gap, layout in product(
                        ("nop", "fsel", "lop3"), ("a", "b"), (False, True), (4, 5), (0, 1)
                    )
                    for lead in range(1, gap)
                )
            for c in selected:
                with module(shell, program(*c)) as fn:
                    rows.append([c, run(fn, buf, host, c[:9], args.reps)])
        finally:
            _check(api.cuMemFree_v2(buf))
    args.output.write_bytes(
        gzip.compress(
            json.dumps(
                dict(
                    gpu="RTX 5090",
                    driver="615.71.10",
                    keys="place bg producer_slot consumer_slot negate gap layout victim_yield bg_yield".split()
                    + (["lead"] if args.interpose else []),
                    sample=[
                        "victim_duration",
                        "background_timestamp_offsets",
                        "five_pair_failure_bitmask_and_lane_count",
                    ],
                    rows=rows,
                ),
                separators=(",", ":"),
            ).encode(),
            mtime=0,
        )
    )


if __name__ == "__main__":
    main()
