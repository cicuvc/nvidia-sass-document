#!/usr/bin/env python3
"""Run the measured MIO burst kernels through SEMU on the CPU.

Uses the exact instruction generator from probe_mio_queue_depth.py. No
driver calls, device launches or remote jobs are required. Each span covers
all participating warps, just like the SR_CLOCKLO hardware measurements.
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
from probe_mio_queue_depth import ACTORS, source  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, execute  # noqa: E402


def measure(cli, root, arch, mode, actors, conflict, mix, count):
    warps = ACTORS[actors]
    threads = (max(warps) + 1) * 32
    target = "sm100a" if arch == 100 else f"sm{arch}"
    program = source(count, mode, warps, conflict, mix)
    cubin = assemble(program, arch=target, check_deps=True)
    arena = Arena()
    size = (max(warps) + 1) * 16
    if mode == "ldg":
        step = 128 if conflict <= 1 else 4096
        size = max(size, 0x1000 + count * step + threads * 4 * max(conflict, 1))
    addr = arena.buffer(bytes(size)).offset
    launch = Launch(arch, "_Z8mioburst", (1, 1, 1), (threads, 1, 1), (1, 1, 1),
                    4096, struct.pack("<Q", addr).hex(), arena.segments, len(arena.before))
    launch.save(root, cubin, arena, reference=False)
    data, result = execute(cli, launch, root / "kernel.cubin", root / "initial.bin",
                           "mechanism", ["--workers=1", "--hazards=trap"])
    if result["mechanism"]["hazard_count"]:
        raise RuntimeError("unexpected hazard in MIO probe")
    clocks = [struct.unpack_from("<QQ", data, addr + 16 * warp) for warp in warps]
    if any(end <= start for start, end in clocks):
        raise RuntimeError(f"missing or invalid timestamp pair in {clocks}")
    return max(end for _, end in clocks) - min(start for start, _ in clocks)


def counts(spec):
    try:
        if "-" in spec:
            low, high = map(int, spec.split("-", 1))
            if 0 <= low <= high <= 100:
                return range(low, high + 1)
        else:
            values = list(map(int, spec.split(",")))
            if 0 <= min(values) <= max(values) <= 100:
                return values
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("use an inclusive range or comma-separated counts in 0..100")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--arch", type=int, choices=(90, 100, 120), default=100)
    parser.add_argument("--mode", choices=("lsu", "lsu128", "lsu_shfl_mix", "ldg",
                                          "shfl", "xu", "cbu", "fp64", "dfma"), default="lsu")
    parser.add_argument("--counts", type=counts, default="0-32")
    parser.add_argument("--actors", choices=ACTORS, default="one")
    parser.add_argument("--conflict", type=int, choices=(0, 1, 2, 4, 8, 16, 32), default=0)
    parser.add_argument("--mix-shfl", type=int, default=0)
    args = parser.parse_args()
    if args.mode == "lsu128" and args.conflict > 8:
        parser.error("the 4096-byte shared allocation permits vector strides up to 8")
    if not 0 <= args.mix_shfl <= 40 or args.mix_shfl and args.mode != "lsu_shfl_mix":
        parser.error("--mix-shfl requires --mode lsu_shfl_mix and a count in 0..40")
    with tempfile.TemporaryDirectory(prefix="semu-mio-") as directory:
        print("N clocks delta")
        previous = None
        for n in args.counts:
            span = measure(args.cli, Path(directory), args.arch, args.mode, args.actors,
                           args.conflict, args.mix_shfl, n)
            print(n, span, "-" if previous is None else span - previous)
            previous = span


if __name__ == "__main__":
    main()
