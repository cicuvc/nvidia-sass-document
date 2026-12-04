"""GB202: LSU/XU source release during sustained fixed-pipe RF reads."""

import argparse
import gzip
import json
import random
import struct
import tempfile
from collections import Counter, namedtuple
from itertools import product
from pathlib import Path

from probe_fixed_raw_mio_return import checked_module, load_image, native_template

OLD, NEW, GUARD = 0x11223344, 0x55667788, 0xA5A5A5A5
ACTORS = {"self": (), "cut": (), "peer": (4,), "three": (4, 8, 12), "other": (1,)}
STRIDE = 32
DESC = "desc[{UR4,UR5}][{R8,R9}"


Case = namedtuple(
    "Case",
    "place count layout parity prefix wait sources phase bg_yield victim cut rotate",
)
RCP = {
    0: 0x7F800000,
    0x3F800000: 0x3F800000,
    0x40000000: 0x3F000000,
    0x40800000: 0x3E800000,
    0x41800000: 0x3D800000,
}


def clock(r, stall=1):
    return f"CS2R {{R{r},R{r + 1}}}, SR_CLOCKLO;[7:7:{{}}:{stall}:0]"


def program(
    place,
    count,
    layout,
    parity,
    prefix,
    wait,
    sources,
    phase,
    bg_yield,
    victim,
    cut,
    rotate,
):
    actors = ACTORS[place]
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "SHR R5, R4, 5;[7:7:{2}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 32, {R2,R3};[7:7:{1}:8:0]",
        "ISETP.EQ.AND P0, PT, R5, RZ, PT;[7:7:{}:13:1]",
    ]
    for i, w in enumerate(actors + (255,) * (3 - len(actors))):
        combine, prev = ("AND", "PT") if i == 0 else ("OR", "P1")
        lines.append(f"ISETP.EQ.{combine} P1, PT, R5, {w}, {prev};[7:7:{{}}:13:1]")
    old_input, new_input = (0x40800000, 0x41800000) if victim == "mufu" else (OLD, NEW)
    data = 42 + parity
    init_regs = [24, 25, 26, 27, 28, 29, 30, 32, 34, 36, 42, 43, 48, 49, 50, 51]
    if rotate:
        init_regs.extend(range(52, 68))
    for r in init_regs:
        v = old_input if r in (42, 43) else 0x3F800000 + r
        if place == "cut" and (24 <= r <= 29 or 52 <= r <= 67):
            v = 0x3F800000
        lines.append(f"MOV32I R{r}, {v:#x};[7:7:{{}}:8:0]")
    bank = parity ^ (layout == "opposite")
    op = "FFMA" if sources == 3 else "FADD"
    flood = []
    for idx in range(count):
        regs = []
        for slot in range(sources):
            operand_bank = parity ^ (slot % 2) if layout == "split" else bank
            reg = 52 + 2 * ((idx + slot) % 8) if rotate else 24 + 2 * slot
            regs.append("RZ" if layout == "rz" else f"R{reg + operand_bank}")
        if sources == 1:
            regs.append("RZ")
        flood.append(f"{op} RZ, {', '.join(regs)};[7:7:{{}}:1:{bg_yield}:0]")
    lines += [
        "BAR.SYNC 0;[7:7:{0}:8:0]",
        "@P1 BRA #label(background);[7:7:{}:5:1]",
        "@!P0 BRA #label(join);[7:7:{}:5:1]",
    ]
    if actors:
        lines += ["NOP;[7:7:{}:8:0]"] * phase
    for i in range(prefix):
        lines.append(
            f"STG.E.128.STRONG.GPU {DESC}+{16384 + 1024 * i}], {{R48,R49,R50,R51}};[7:7:{{}}:1:0]"
        )
    target = {
        "shfl": f"SHFL.BFLY PT, R68, R{data}, RZ, 0x1f;[4:5:{{}}:2:0]",
        "mufu": f"MUFU.RCP R68, R{data};[4:5:{{}}:2:0]",
        "stg": f"STG.E.STRONG.GPU {DESC}+16], R{data};[7:5:{{}}:2:0]",
    }[victim]
    lines += [clock(30), target]
    if place == "cut":
        # Same opcode, sources and schedule as the rest of the burst. Only
        # this instruction writes the STG/SHFL source instead of discarding it.
        flood[cut] = flood[cut].replace(f"{op} RZ,", f"{op} R{data},", 1)
        if wait:
            flood[cut] = flood[cut].replace("{}", "{5}")
    if not actors:
        lines.extend(flood)
    # Compare with identical timed code lacking only the source-release wait.
    lines.append(clock(32))
    if place != "cut":
        lines.append(
            f"MOV32I R{data}, {new_input:#x};[7:7:{{{'5' if wait else ''}}}:1:0]"
        )
    lines += [
        clock(34, 8),
        "BRA #label(join);[7:7:{}:5:1]",
        "#def_label(background)",
        clock(30),
    ]
    if actors:
        lines.extend(flood)
    lines += [clock(34, 8), "#def_label(join)", "BAR.SYNC 0;[7:7:{5}:8:0]"]
    if victim != "stg":
        lines.append(f"@P0 STG.E.STRONG.GPU {DESC}+16], R68;[7:7:{{4}}:8:0]")
    for r, off in ((30, 0), (32, 4), (34, 8), (data, 12)):
        lines.append(f"STG.E.STRONG.GPU {DESC}+{off}], R{r};[7:7:{{}}:8:0]")
    return lines


def delta(a, b):
    return ((a - b + 2**31) % 2**32) - 2**31


def run(template, case, reps):
    actors = ACTORS[case.place]
    old_src, new_src = (0x40800000, 0x41800000) if case.victim == "mufu" else (OLD, NEW)
    if case.place == "cut":
        new_src = (
            0
            if case.layout == "rz"
            else (0x3F800000 if case.sources == 1 else 0x40000000)
        )
    old_result, new_result = (
        (RCP[old_src], RCP[new_src]) if case.victim == "mufu" else (old_src, new_src)
    )
    threads = 32 * (1 + max(actors, default=0))
    mod = checked_module(load_image(template, program(*case)))
    size = 16384 + 1024 * case.prefix
    buf = mod.devmem_alloc(size)
    hist = Counter()
    try:
        for rep in range(reps + 1):
            mod.devmem_set(buf, GUARD, threads * STRIDE // 4)
            mod.launch("rfprobe", grid=(1,), block=(threads,), args=[buf, 0])
            mod.synchronize()
            raw = mod.device_read(buf, threads * STRIDE)

            def row(raw, w):
                rows = {
                    struct.unpack_from("<5I", raw, (w * 32 + lane) * STRIDE)
                    for lane in range(32)
                }
                if len(rows) != 1:
                    raise ValueError((case, w, rows))
                return rows.pop()

            start, body, end, reg, stored = row(raw, 0)
            if reg != new_src or stored not in (
                (old_result,) if case.wait else (old_result, new_result)
            ):
                raise ValueError((case, reg, stored))
            windows = []
            for w in actors:
                first, _, last, reg, marker = row(raw, w)
                if reg != old_src or marker != GUARD or delta(last, first) <= 0:
                    raise ValueError((case, w, reg, marker, first, last))
                windows.extend((delta(first, start), delta(last, start)))
            if not 0 <= delta(body, start) <= delta(end, start):
                raise ValueError((case, start, body, end))
            if rep:
                hist[
                    (
                        delta(body, start),
                        delta(end, start),
                        int(stored == new_result),
                        *windows,
                    )
                ] += 1
    finally:
        mod.devmem_free(buf)
    return {**case._asdict(), "hist": [[*k, v] for k, v in sorted(hist.items())]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--places", nargs="+", choices=ACTORS, required=True)
    p.add_argument("--counts", nargs="+", type=int, required=True)
    p.add_argument(
        "--layouts",
        nargs="+",
        choices=["same", "opposite", "rz", "split"],
        default=["same", "opposite", "rz"],
    )
    p.add_argument("--parities", nargs="+", type=int, choices=[0, 1], default=[0, 1])
    p.add_argument("--prefix", nargs="+", type=int, default=[0, 6])
    p.add_argument("--sources", nargs="+", type=int, choices=[1, 2, 3], default=[3])
    p.add_argument("--phase", nargs="+", type=int, default=[8])
    p.add_argument("--bg-yield", nargs="+", type=int, choices=[0, 1], default=[0])
    p.add_argument(
        "--victims", nargs="+", choices=["stg", "shfl", "mufu"], default=["stg"]
    )
    p.add_argument(
        "--cut",
        type=int,
        nargs="+",
        default=[0],
        help="number of fixed reads before the arithmetic instruction that overwrites the MIO source",
    )
    p.add_argument(
        "--rotate",
        action="store_true",
        help="rotate sources across eight registers per bank",
    )
    p.add_argument("--reps", type=int, default=48)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if min(args.counts + args.phase + args.prefix) < 0 or args.reps < 1:
        p.error("invalid sweep or repetition count")
    if "cut" in args.places and (
        min(args.cut) < 0 or max(args.cut) >= min(args.counts)
    ):
        p.error("cut mode requires a cut inside every burst")
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(
            Path(tmp),
            "/usr/local/cuda-13.4/bin/ptxas",
            padding_stores=max(args.counts + args.phase)
            + max(args.phase)
            + max(args.prefix)
            + 32,
        )
    cases = list(
        product(
            args.places,
            args.counts,
            args.layouts,
            args.parities,
            args.prefix,
            [0, 1],
            args.sources,
            args.phase,
            args.bg_yield,
            args.victims,
            args.cut,
            [args.rotate],
        )
    )
    random.Random(5090).shuffle(cases)
    results = [run(shell, Case(*c), args.reps) for c in cases]
    data = {
        "gpu": "RTX 5090",
        "hist": "body_minus_start end_minus_start stored_new [bg_start_minus_start bg_end_minus_start per actor] launches",
        "reps": args.reps,
        "results": results,
    }
    args.output.write_bytes(
        gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
    )


if __name__ == "__main__":
    main()
