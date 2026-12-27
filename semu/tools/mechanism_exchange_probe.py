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
from semu.tools.triton_replay import Arena, Launch, execute  # noqa: E402


def measure(cli, directory, program, entry, warps, shared):
    arena = Arena()
    output = arena.buffer(bytes(16 * warps)).offset
    # The active roles branch to different regions of the same program.
    # SEMU checks the dynamic dependencies rather than a linear scan.
    cubin = assemble(program, arch="sm100a", check_deps=False)
    launch = Launch(100, entry, (1, 1, 1), (warps * 32, 1, 1), (1, 1, 1),
                    shared, struct.pack("<Q", output).hex(), arena.segments, len(arena.before))
    launch.save(directory, cubin, arena, reference=False)
    data, result = execute(cli, launch, directory / "kernel.cubin", directory / "initial.bin",
                           "mechanism", ["--workers=1", "--hazards=report",
                                         "--instruction-limit=16000"])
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


def tensor(args, directory):
    print("workload mma_count mma_clocks lds_clocks hazards")
    for mode in ("lds", "mma", "combined"):
        mma, lds = mode != "lds", mode != "mma"
        text = tensor_source("sm100sat", mma, lds, args.mma_count, 12)
        if args.protect_setup and mma:
            original = "LDS R10, [UR5];[0:7:{}:1:0]"
            if text.count(original) != 1:
                raise RuntimeError("TMEM setup changed, check the original probe")
            text = text.replace(original, "LDS R10, [UR5];[0:7:{}:2:0]")
        clocks, hazards = measure(args.cli, directory, text, "_Z8sm100sat", 5, 0x3400)
        print(mode, args.mma_count if mma else 0, span(clocks[:1]) if mma else "-",
              span(clocks[1:]) if lds else "-", hazards)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--probe", choices=("all", "shuffle", "tensor"), default="all")
    parser.add_argument("--mma-count", type=int, choices=(1, 2, 3, 4), default=4)
    parser.add_argument("--protect-setup", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-b200-") as name:
        directory = Path(name)
        if args.probe in ("all", "shuffle"):
            shuffle(args, directory)
        if args.probe in ("all", "tensor"):
            tensor(args, directory)


if __name__ == "__main__":
    main()
