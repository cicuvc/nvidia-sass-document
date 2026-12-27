#!/usr/bin/env python3
"""Benchmark validated semu replay cases, nvcc SAXPY and a short arithmetic loop.

Only generated CUDA kernels need nvcc. Nothing executes on the GPU.
Each case first runs through triton_replay with its independent reference.
The benchmark process then checks global memory and execution counts against
the fast scalar backend on every launch, including warmup launches. By default
it also compares registers, local and shared memory, barriers and exit state.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
from statistics import median
import struct
import subprocess
import sys
import tempfile
from time import perf_counter_ns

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


def repeat_rows(case, dest, rows):
    """Repeat independent programs with their original input/reference rows."""
    desc = Launch.load(case)
    widths = {"_rows": (193, 1), "_scan": (193, 193), "_argmax": (193, 1),
              "_sort": (128, 128), "_histogram": (512, 32)}
    if (desc.kernel not in widths or tuple(desc.grid[1:]) != (1, 1) or desc.grid[0] < 1
            or tuple(desc.cluster) != (1, 1, 1) or tuple(desc.block) != (128, 1, 1)
            or len(desc.segments) != 2 or desc.arrays or desc.cooperative_grid or desc.launch_pdl):
        raise ValueError("--rows requires the standard reduce, scan, argmax, sort or histogram case")
    params = bytearray.fromhex(desc.params)
    columns, outputs = widths[desc.kernel]
    has_columns = desc.kernel in ("_rows", "_scan", "_argmax")
    hidden = 20 if has_columns else 16
    if len(params) < hidden or (has_columns and struct.unpack_from("<I", params, 16)[0] != columns):
        raise ValueError("unexpected row parameters")
    if any(params[hidden:]):
        raise ValueError("cannot relocate a launch with nonzero hidden parameters")
    old_rows = desc.grid[0]
    before = (case / "initial.bin").read_bytes()
    expected = (case / "expected.bin").read_bytes()
    if len(before) != len(expected) or desc.scratch_start != len(before):
        raise ValueError("expected equal input/reference images without global scratch")
    arena = Arena()
    for i, width in enumerate((columns, outputs)):
        base, size = desc.segments[i]
        if (size != old_rows * width * 4 or base < 0 or base + size > len(before) or
                struct.unpack_from("<Q", params, i * 8)[0] != base):
            raise ValueError("unexpected row layout")

        def tile(image):
            data = image[base:base + size]
            return data * (rows // old_rows) + data[:(rows % old_rows) * width * 4]

        pointer = arena.buffer(tile(before), tile(expected))
        struct.pack_into("<Q", params, i * 8, pointer.offset)
    launch = replace(desc, params=params.hex(), grid=(rows, 1, 1),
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
    if getattr(args, "observe", None):
        command.append(f"--observe={args.observe}")
    command.extend(["--case", case, desc.kernel, desc.params, *map(str, numbers)])
    if desc.cooperative_grid:
        command.append("--cooperative")
    results = [json.loads(line) for line in subprocess.check_output(command, text=True).splitlines()]
    # Optional wall times include a fresh CLI, decoding, I/O, and the
    # independent output check. Rotate backend order just like the C++ run.
    samples = getattr(args, "cli_samples", 0)
    if samples:
        times = {r["backend"]: [] for r in results}
        for i in range(samples):
            start = i % len(results)
            for row in results[start:] + results[:start]:
                backend = row["backend"]
                extra = [f"--fast-backend={backend}", f"--fast-fallback={policy}",
                         f"--workers={args.workers}", f"--instruction-limit={1 << 40}"]
                begin = perf_counter_ns()
                report = replay(args.build / "cli/semu", case, mode="fast", extra=extra)
                times[backend].append((perf_counter_ns() - begin) / 1e6)
                if report["dynamic_instructions"] != row["warp_instructions"]:
                    raise AssertionError(f"CLI instruction count mismatch for {label}/{backend}")
        for row in results:
            data = sorted(times[row["backend"]])
            row.update(cli_samples=samples, cli_median_ms=median(data),
                       cli_min_ms=data[0], cli_max_ms=data[-1])
    # Multiple replay cases can have the same symbol, e.g. _convert.
    for row in results:
        print(json.dumps({"case": label, **row}, separators=(",", ":")))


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
    parser.add_argument("--observe", choices=("l1", "l2", "memory", "race", "trace"),
                        help="time functional observation using the fast scalar backend. "
                             "memory combines L1 and L2")
    parser.add_argument("--checked", action="store_true",
                        help="use exceptional fallback (RunOptions default, CLI default is none)")
    parser.add_argument("--samples", type=int, default=15)
    parser.add_argument("--cli-samples", type=int, default=0,
                        help="also time this many fresh CLI replays per backend (requires --summary)")
    dimensions = parser.add_mutually_exclusive_group()
    dimensions.add_argument("--size", type=int, help="element count for the supported 1D cases")
    dimensions.add_argument("--rows", type=int,
                            help="repeat rows of reduce, scan, argmax, sort or histogram cases")
    args = parser.parse_args()
    if not args.cases and not any(getattr(args, name) for name in generators.values()):
        parser.error("specify saved cases or a CUDA kernel generator")
    if args.allow_polling and (args.summary or args.workers != 1):
        parser.error("--allow-polling requires snapshots and one worker")
    if args.size is not None and not 1 <= args.size <= (1 << 20):
        parser.error("--size must be between 1 and 1048576")
    if args.rows is not None and (not 1 <= args.rows <= 65536 or
                                  any(getattr(args, name) for name in generators.values())):
        parser.error("--rows requires 1..65536 rows and saved cases only")
    if args.observe and args.cli_samples:
        parser.error("--observe measures in-process execution only")
    if args.cli_samples < 0 or (args.cli_samples and not args.summary):
        parser.error("--cli-samples requires a non-negative count and --summary")
    for case in args.cases:
        label = case.name
        with tempfile.TemporaryDirectory(prefix="semu-bench-") as path:
            if args.size:
                resize(case, Path(path), args.size)
                case = Path(path)
            if args.rows:
                repeat_rows(case, Path(path), args.rows)
                case = Path(path)
            bench(args, case, label)
    for name in generators.values():
        for arch in getattr(args, name) or ():
            with tempfile.TemporaryDirectory(prefix="semu-bench-") as path:
                arithmetic_case(Path(path), arch, args.size or 509, name)
                bench(args, Path(path), name)


if __name__ == "__main__":
    main()
