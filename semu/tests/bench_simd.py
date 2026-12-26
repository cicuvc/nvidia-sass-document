#!/usr/bin/env python3
"""Benchmark validated semu replay cases, nvcc SAXPY and a short arithmetic loop.

Only generated CUDA kernels need nvcc. Nothing executes on the GPU.
Each case first runs through triton_replay with its independent reference.
The benchmark process then checks global memory and execution counts against
the fast scalar backend on every launch, including warmup launches. By default
it also retains and compares the complete register state.
"""
import argparse
from dataclasses import replace
import json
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


def arithmetic_case(dest, arch, n, name):
    loop = name != "saxpy"
    source = dest / (name + ".cu")
    text = """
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
"""
    if name == "saxpy_unrolled":
        text = text.replace("#pragma unroll 1\n", "").replace("saxpy_loop", name)
    if name in ("half_loop", "bf16_loop"):
        header, convert = (
            ("cuda_fp16.h", "__half2float(__float2half_rn({}))")
            if name == "half_loop" else
            ("cuda_bf16.h", "__bfloat162float(__float2bfloat16_rn({}))")
        )
        expr = "__fmaf_rn(x, -1.0f, y)"
        text = f"#include <{header}>\n" + text.replace(expr, convert.format(expr))
        text = text.replace("saxpy_loop", name)
    source.write_text(text)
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


def bench(args, case, label):
    desc = Launch.load(case)
    policy = "exceptional" if args.checked else "none"
    # Match the timed C++ launches. A grid of 65,536 CTAs alone can
    # exceed the general CLI limit even in a short scalar program.
    replay(args.build / "cli/semu", case, mode="fast",
           extra=["--fast-backend=scalar", f"--fast-fallback={policy}", "--workers=1",
                  f"--instruction-limit={1 << 40}"])
    numbers = (*desc.grid, *desc.block, *desc.cluster, desc.shared, args.workers, args.samples)
    command = [args.build / "tests/semu_bench_simd"]
    if args.checked:
        command.append("--checked")
    if args.summary:
        command.append("--summary")
    if args.allow_polling:
        command.append("--allow-polling")
    command.extend(["--case", case, desc.kernel, desc.params, *map(str, numbers)])
    if desc.cooperative_grid:
        command.append("--cooperative")
    # Multiple replay cases can have the same symbol, e.g. _convert.
    for line in subprocess.check_output(command, text=True).splitlines():
        print(json.dumps({"case": label, **json.loads(line)}, separators=(",", ":")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path, nargs="*")
    parser.add_argument("--build", type=Path, default=ROOT / "semu/build-rel")
    generators = {"saxpy": "saxpy", "loop": "saxpy_loop", "unrolled": "saxpy_unrolled",
                  "half-loop": "half_loop", "bf16-loop": "bf16_loop"}
    for key, name in generators.items():
        parser.add_argument(f"--{key}", dest=name, type=int, choices=(90, 100, 120),
                            action="append")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--summary", action="store_true",
                        help="retire finished CTAs without saving register snapshots")
    parser.add_argument("--allow-polling", action="store_true",
                        help="check per-PC visits and allow paired TRYWAIT/backedge count "
                             "differences with one worker and full snapshots")
    parser.add_argument("--checked", action="store_true",
                        help="use the default exceptional floating-point fallback")
    parser.add_argument("--samples", type=int, default=15)
    parser.add_argument("--size", type=int, help="element count for the supported 1D cases")
    args = parser.parse_args()
    if not args.cases and not any(getattr(args, name) for name in generators.values()):
        parser.error("specify saved cases or a CUDA kernel generator")
    if args.allow_polling and (args.summary or args.workers != 1):
        parser.error("--allow-polling requires snapshots and one worker")
    if args.size is not None and not 1 <= args.size <= (1 << 20):
        parser.error("--size must be between 1 and 1048576")
    for case in args.cases:
        label = case.name
        with tempfile.TemporaryDirectory(prefix="semu-bench-") as path:
            if args.size:
                resize(case, Path(path), args.size)
                case = Path(path)
            bench(args, case, label)
    for name in generators.values():
        for arch in getattr(args, name) or ():
            with tempfile.TemporaryDirectory(prefix="semu-bench-") as path:
                arithmetic_case(Path(path), arch, args.size or 509, name)
                bench(args, Path(path), name)


if __name__ == "__main__":
    main()
