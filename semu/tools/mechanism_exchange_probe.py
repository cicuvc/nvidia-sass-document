#!/usr/bin/env python3
"""Replay B200 shared service probes using only the CPU simulator.

The original TMEM allocation sequence reads LDS R10 on an adjacent W1
req. --protect-setup inserts one clock there, outside the timed bursts.
The probe reports potential hazards for the original sequence by default.
"""

import argparse
from pathlib import Path
import struct
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/asm_construct"))
from assembler import assemble  # noqa: E402
from probe_sm100_fp64_shfl_queue import source as shuffle_source  # noqa: E402
from probe_sm100_utchmma_lds_saturation import source as tensor_source  # noqa: E402
from probe_sm100_utchmma_sttm_rmw import source as bulk_source  # noqa: E402
from probe_sm100_tmem_layout_bank_timing import source as bank_source  # noqa: E402
from probe_sm100_utccp_warpx4_peak import source as broadcast_source  # noqa: E402
from probe_tcgen05_utccp_sttm_raw import make_source as copy_source  # noqa: E402
from probe_tcgen05_ldtm_bare_schedule import make_source as load_source  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, execute  # noqa: E402


def measure(cli, directory, program, entry, warps, shared, *, limit=16000, output_size=0):
    arena = Arena()
    output = arena.buffer(bytes(max(output_size, 16 * warps))).offset
    # The active roles branch to different regions of the same program.
    # SEMU checks the dynamic dependencies rather than a linear scan.
    cubin = assemble(program, arch="sm100a", check_deps=False)
    launch = Launch(100, entry, (1, 1, 1), (warps * 32, 1, 1), (1, 1, 1),
                    shared, struct.pack("<Q", output).hex(), arena.segments, len(arena.before))
    launch.save(directory, cubin, arena, reference=False)
    data, result = execute(cli, launch, directory / "kernel.cubin", directory / "initial.bin",
                           "mechanism", ["--workers=1", "--hazards=report",
                                         f"--instruction-limit={limit}"])
    clocks = [struct.unpack_from("<QQ", data, output + 16 * warp) for warp in range(warps)]
    return clocks, result["mechanism"]["hazard_count"]


def span(clocks):
    if any(start >= end for start, end in clocks):
        raise RuntimeError(f"missing or invalid timestamp pair in {clocks}")
    return max(end for _, end in clocks) - min(start for start, _ in clocks)


def shuffle(args, directory):
    print("warp_0 background delay_0 delay_16 delay_32 delay_64 hazards")
    for victim in ("shfl", "dadd", "nop"):
        for background in ("nop", "shfl", "off", "dadd", "dadd_off"):
            intervals = []
            total = 0
            for delay in (0, 2, 4, 8):
                text = shuffle_source(victim, background, delay, 64, 256)
                clocks, hazards = measure(args.cli, directory, text, "_Z8fp64shfl", 4, 4096)
                intervals.append(span(clocks[:1]))
                total += hazards
            print(victim, background, *intervals, total)


def protect(text, before):
    original = f"LDS R10, [UR5];[0:7:{{{before}}}:1:0]"
    if text.count(original) != 1:
        raise RuntimeError("TMEM setup changed, check the original probe")
    return text.replace(original, original.replace(":1:0]", ":2:0]"))


def tensor(args, directory):
    print("workload mma_count mma_clocks lds_clocks hazards")
    for mode in ("lds", "mma", "combined"):
        mma, lds = mode != "lds", mode != "mma"
        text = tensor_source("sm100sat", mma, lds, args.mma_count, 12)
        if args.protect_setup and mma:
            text = protect(text, "")
        clocks, hazards = measure(args.cli, directory, text, "_Z8sm100sat", 5, 0x3400)
        print(mode, args.mma_count if mma else 0, span(clocks[:1]) if mma else "-",
              span(clocks[1:]) if lds else "-", hazards)


def tmem(args, directory):
    print("op width loads_per_batch scoreboards columns clocks hazards")

    def stream(count, paired, width, columns):
        name, text = load_source(count, 128, paired, columns, width)
        entry = f"_Z{len(name)}{name}"
        clocks, hazards = measure(args.cli, directory, text, entry, 1, 0x1000)
        boards = count // 2 if paired else min(count, 6)
        pattern = ",".join(map(str, columns))
        print("ldtm", width, count, boards, pattern, span(clocks), hazards)

    for count in (4, 6, 8):
        for paired in (False, True):
            stream(count, paired, 16, (0,))
    for width in (1, 2, 4, 8, 16):
        for columns in ((0,), (1,), (0, 1)):
            stream(12, True, width, columns)


def banks(args, directory):
    print("op layout count clocks hazards")
    for op, layout in (("sttm", "normal_x2"), ("sttm", "normal_x4"), ("sttm", "normal_x8"),
                       ("sttm", "half0_x2"), ("sttm", "16x64_x2"),
                       ("sttm", "16x128_x4"), ("sttm", "16x256_x1"), ("ldtm", "16x256_x1")):
        text = bank_source("sm100banks", layout, 0, 6144, op=op)
        if args.protect_setup:
            text = protect(text, "0")
        clocks, hazards = measure(args.cli, directory, text, "_Z10sm100banks", 1, 0x800)
        print(op, layout, 6144, span(clocks), hazards)


def copies(args, directory):
    # These throughput probes overwrite a single tile while older
    # copies are in flight. Preserve their overlap diagnostics.
    print("shape warps copies_per_warp schedule clocks hazards")
    for count in (4, 8, 16, 32):
        name, text = copy_source("cp", batches=1, cp_per_batch=count)
        clocks, hazards = measure(args.cli, directory, text, f"_Z{len(name)}{name}", 1, 0x2000)
        print("128x256", 1, count, "serial", span(clocks), hazards)
    for warps, count in ((4, 512), (4, 1024), (8, 1024)):
        schedules = ("none", "serial", "round3") if warps == 4 else ("none",)
        for schedule in schedules:
            text = broadcast_source("sm100copies", count // 16, 16, schedule, warps)
            if args.protect_setup:
                text = protect(text, "")
            clocks, hazards = measure(args.cli, directory, text, "_Z11sm100copies", warps, 0x2000,
                                       limit=120000)
            print("warpx4", warps, count, schedule, span(clocks), hazards)


def bulk(args, directory):
    print("direction copies mma_clocks copy_clocks hazards")
    for direction, count in (("gs", 64), ("sg", 192)):
        for mma in (False, True):
            text = bulk_source("sm100bulk", mma, None, 0, 128, False, mma_count=128,
                               ublk_direction=direction, ublk_size=4096, ublk_copies=count)
            if args.protect_setup:
                text = protect(text, "")
            # Warp 3 reuses one payload at out+0x1000 in each iteration.
            clocks, hazards = measure(args.cli, directory, text, "_Z9sm100bulk", 4, 0x7000,
                                       limit=120000, output_size=0x2000)
            print(direction, count, span(clocks[:1]) if mma else "-", span(clocks[3:]), hazards)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--probe", choices=("all", "shuffle", "tensor", "tmem", "banks", "copy", "bulk"),
                        default="all")
    parser.add_argument("--mma-count", type=int, choices=(1, 2, 3, 4), default=4)
    parser.add_argument("--protect-setup", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-b200-") as name:
        directory = Path(name)
        if args.probe in ("all", "shuffle"):
            shuffle(args, directory)
        if args.probe in ("all", "tensor"):
            tensor(args, directory)
        if args.probe in ("all", "tmem"):
            tmem(args, directory)
        if args.probe in ("all", "banks"):
            banks(args, directory)
        if args.probe in ("all", "copy"):
            copies(args, directory)
        if args.probe in ("all", "bulk"):
            bulk(args, directory)


if __name__ == "__main__":
    main()
