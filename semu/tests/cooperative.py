#!/usr/bin/env python3
"""Compile CUDA grid_group with nvcc, then run its two barriers entirely on CPU."""
import argparse
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


CUDA = r"""
#include <cooperative_groups.h>

extern "C" __global__ void exchange(unsigned* data, unsigned* result) {
    const auto grid = cooperative_groups::this_grid();
    const unsigned n = gridDim.x * gridDim.y * gridDim.z;
    const unsigned i = blockIdx.x + gridDim.x * (blockIdx.y + gridDim.y * blockIdx.z);
    if (!grid.is_valid()) {
        if (!threadIdx.x) result[i] = 0xffffffff;
        return;
    }
    if (!threadIdx.x) data[i] = i + 2;
    grid.sync();
    if (!threadIdx.x) result[i] = data[(i + 1) % n];
    grid.sync();
    if (!threadIdx.x) data[i] = result[(i + 2) % n] + 20;
}

// Negative control. Identical values make the output deterministic while
// the conflicting stores remain unordered.
extern "C" __global__ void unordered(unsigned* data) {
    if (!threadIdx.x) *data = 7;
}
"""


def check(cli, root, blob, arch, grid, threads, cooperative=True):
    blocks = math.prod(grid)
    arena = Arena()

    def buffer(expected):
        return arena.buffer(bytes(4 * blocks), struct.pack(f"<{blocks}I", *expected)).offset

    data = buffer([22 + (i + 3) % blocks if cooperative else 0 for i in range(blocks)])
    result = buffer([2 + (i + 1) % blocks if cooperative else 0xffffffff for i in range(blocks)])
    launch = Launch(arch, "exchange", grid, (threads, 1, 1), (1, 1, 1), 0,
                    struct.pack("<QQ", data, result).hex(), arena.segments, len(arena.before),
                    cooperative_grid=cooperative)
    launch.save(root, blob, arena)
    for mode in ("precise", "fast", "mechanism"):
        extra = ["--workers=4", "--instruction-limit=1000000", "--race"]
        if mode == "mechanism":
            extra.append("--hazards=trap")
        report = replay(cli, root, mode, extra)
        if cooperative and report["workers"] != 1:
            raise AssertionError("cooperative grid must share a scheduler")
        if report["races"]:
            raise AssertionError(f"sm{arch} {mode} grid {grid} raced at {report['races'][0]}")


def check_unordered(cli, root, blob, arch):
    arena = Arena()
    addr = arena.buffer(bytes(4), struct.pack("<I", 7)).offset
    launch = Launch(arch, "unordered", (2, 1, 1), (32, 1, 1), (1, 1, 1), 0,
                    struct.pack("<Q", addr).hex(), arena.segments, len(arena.before),
                    cooperative_grid=True)
    launch.save(root, blob, arena)
    report = replay(cli, root, "mechanism", ["--race", "--hazards=trap"])
    if len(report["races"]) != 1 or report["races"][0]["overlap"] != [addr, addr + 4]:
        raise AssertionError(f"sm{arch} missed the unordered write pair")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--nvcc", default="nvcc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / "sync.cu"
        src.write_text(CUDA)
        binary = root / "exchange.cubin"
        for arch in (90, 100, 120):
            subprocess.run([args.nvcc, f"-arch=sm_{arch}", "--cubin", str(src),
                            "-o", str(binary)], check=True)
            blob = binary.read_bytes()
            check(args.cli, root, blob, arch, (4, 1, 1), 37, False)
            for grid, threads in (((1, 1, 1), 1), ((4, 1, 1), 37), ((2, 2, 2), 64)):
                check(args.cli, root, blob, arch, grid, threads)
            check_unordered(args.cli, root, blob, arch)
            print(f"sm{arch} grid validity and two grid.sync() phases passed in all modes")


if __name__ == "__main__":
    main()
