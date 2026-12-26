#!/usr/bin/env python3
"""Benchmark validated semu replay cases, nvcc SAXPY and a short arithmetic loop.

Only --saxpy and --loop need nvcc. Nothing executes on the GPU.
Each case first runs through triton_replay with its independent reference.
The benchmark process then checks all registers and memory against the fast
scalar backend on every launch, including warmup launches.
"""
import argparse
from dataclasses import replace
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Arena, Launch, replay


def resize(case, dest, n):
    """Tile the inputs and per-element reference of a known 128-wide workload."""
    desc = Launch.load(case)
    arrays = {"_masked_add": 3, "_affine": 3, "_bits": 2}.get(desc.kernel)
    if (not arrays or len(desc.segments) != arrays or tuple(desc.block) != (128, 1, 1)
            or tuple(desc.cluster) != (1, 1, 1)):
        raise ValueError("--size requires the 128-wide add, affine or integer case")
    params = bytearray.fromhex(desc.params)
    old_n, = struct.unpack_from("<I", params, 8 * arrays)
    if not old_n or any(params[8 * arrays + 4:]):
        raise ValueError("unexpected hidden parameters")
    before = (case / "initial.bin").read_bytes()
    expected = (case / "expected.bin").read_bytes()
    arena = Arena()
    for i, (base, size) in enumerate(desc.segments):
        if size < old_n * 4 or struct.unpack_from("<Q", params, i * 8)[0] != base:
            raise ValueError("unexpected pointer layout")

        def tile(image):
            data = image[base:base + old_n * 4]
            tail = image[base + old_n * 4:base + size]
            return (data * ((n + old_n - 1) // old_n))[:n * 4] + tail

        pointer = arena.buffer(tile(before), tile(expected))
        struct.pack_into("<Q", params, i * 8, pointer.offset)
    struct.pack_into("<I", params, 8 * arrays, n)
    launch = replace(desc, params=params.hex(), grid=((n + 127) // 128, 1, 1),
                     segments=arena.segments, scratch_start=len(arena.before))
    launch.save(dest, (case / "kernel.cubin").read_bytes(), arena)


def arithmetic_case(dest, arch, n, loop):
    name = "saxpy_loop" if loop else "saxpy"
    source = dest / (name + ".cu")
    source.write_text("""
extern "C" __global__ void saxpy_loop(float* out, const float* a, const float* b,
                                      int n, int iterations) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    float x = a[i], y = b[i];
#pragma unroll 1
    for (int j = 0; j < iterations; ++j)
        x = __fmaf_rn(x, -1.0f, y);
    out[i] = x;
}
""" if loop else """
extern "C" __global__ void saxpy(float* out, const float* a, const float* b, int n) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) out[i] = 2.0f * a[i] + b[i];
}
""")
    cubin = dest / (name + ".cubin")
    subprocess.run(["nvcc", "--cubin", f"-arch=sm_{arch}", source, "-o", cubin], check=True)
    # Small dyadic values make the reference independent of FP contraction.
    a = [((i % 31) - 15) * 0.25 for i in range(n)]
    b = [((i % 97) - 48) * 0.125 for i in range(n)]
    arena = Arena()
    x = arena.buffer(struct.pack(f"<{n}f", *a))
    y = arena.buffer(struct.pack(f"<{n}f", *b))
    # x <- y - x is its own inverse. After 255 iterations the result is y - x.
    expected = (v - u if loop else 2 * u + v for u, v in zip(a, b))
    out = arena.buffer(b"\x9d" * (n * 4), struct.pack(f"<{n}f", *expected))
    params = struct.pack("<QQQI", out.offset, x.offset, y.offset, n)
    if loop:
        params += struct.pack("<I", 255)
    launch = Launch(arch, name, ((n + 127) // 128, 1, 1), (128, 1, 1), (1, 1, 1),
                    0, params.hex(), arena.segments, len(arena.before))
    launch.save(dest, cubin.read_bytes(), arena)


def bench(args, case):
    desc = Launch.load(case)
    replay(args.build / "cli/semu", case, mode="fast",
           extra=["--fast-backend=scalar", "--fast-fallback=none", "--workers=1"])
    numbers = (*desc.grid, *desc.block, *desc.cluster, desc.shared, args.workers, args.samples)
    subprocess.run([args.build / "tests/semu_bench_simd", "--case", case,
                    desc.kernel, desc.params, *map(str, numbers)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path, nargs="*")
    parser.add_argument("--build", type=Path, default=ROOT / "semu/build-rel")
    parser.add_argument("--saxpy", type=int, choices=(90, 100, 120), action="append")
    parser.add_argument("--loop", type=int, choices=(90, 100, 120), action="append")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--samples", type=int, default=15)
    parser.add_argument("--size", type=int, help="element count for the supported 1D cases")
    args = parser.parse_args()
    if not args.cases and not args.saxpy and not args.loop:
        parser.error("specify saved cases, --saxpy or --loop")
    if args.size is not None and not 1 <= args.size <= (1 << 20):
        parser.error("--size must be between 1 and 1048576")
    for case in args.cases:
        with tempfile.TemporaryDirectory(prefix="semu-bench-") as path:
            if args.size:
                resize(case, Path(path), args.size)
                case = Path(path)
            bench(args, case)
    for loop, arches in ((False, args.saxpy), (True, args.loop)):
        for arch in arches or ():
            with tempfile.TemporaryDirectory(prefix="semu-bench-") as path:
                arithmetic_case(Path(path), arch, args.size or 509, loop)
                bench(args, Path(path))


if __name__ == "__main__":
    main()
