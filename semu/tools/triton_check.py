#!/usr/bin/env python3
"""Offline Triton -> real cubin -> semu differential. Requires Triton 3.7.

Uses the repository's masked-add kernel and portval's PTX + KPARAM ABI.
No CUDA context or device is needed. Run with --keep DIR to save inputs
for the dependency-free triton_replay.py runner.
"""
import argparse
import importlib.util
from pathlib import Path
import sys
import tempfile

import numpy as np
import triton
import triton.language as tl
from triton.backends.compiler import GPUTarget
from triton.compiler import ASTSource

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from portval.triton_abi import build_launch_abi
from sassdbg.lift import extract_params
from semu.tests.triton_gemm import GEMM_CASES, gemm_case
from semu.tests.triton_matrix import workloads as matrix_workloads
from semu.tests.triton_ops import workloads as operator_workloads
from semu.tools.triton_replay import Arena, prepare, replay


def repo_add():
    spec = importlib.util.spec_from_file_location(
        "semu_masked_add", ROOT / "tests/triton/test_masked_add.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._masked_add


@triton.jit
def _affine(x, y, output, n, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    a = tl.load(x + i, i < n, 0.0)
    b = tl.load(y + i, i < n, 0.0)
    # Exact binary inputs keep the NumPy reference independent of FMA fusion.
    t = a * -2.0 + b
    u = t * 0.5 + a
    v = u + b
    tl.store(output + i, tl.where(a > b, t, v), i < n)


@triton.jit
def _bits(x, output, n, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    a = tl.load(x + i, i < n, 0)
    val = ((a ^ (a >> 13)) * 7919) + (a << 5)
    tl.store(output + i, tl.where(a < 0, ~val, val), i < n)


@triton.jit
def _single_writer(in_out_ptr):
    index = tl.program_id(0)
    value = tl.load(in_out_ptr + index)
    tl.store(in_out_ptr + index, value * 2)


# One launch of Triton 3.7.1 test_load_store_same_ptr. Keep this large
# grid out of workloads(), whose defaults include per-CTA mechanism state.
SINGLE_WRITER = "single_writer_65536"


def single_writer_case():
    data = np.ones(65536, dtype=np.float32)
    return (SINGLE_WRITER, _single_writer, ("*fp32",), ((data, data * 2),),
            {}, (data.size,), 32, True)


@triton.jit
def _rows(x, output, columns, BLOCK: tl.constexpr):
    row = tl.program_id(0)
    i = tl.arange(0, BLOCK)
    a = tl.load(x + row * columns + i, i < columns, 0)
    tl.store(output + row, tl.sum(a, 0))


@triton.jit
def _transpose(x, output, M: tl.constexpr, N: tl.constexpr):
    r = tl.arange(0, M)[:, None]
    c = tl.arange(0, N)[None, :]
    v = tl.load(x + r * N + c)
    tl.store(output + r + c * M, v)


@triton.jit
def _convert(x, output, size, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    val = tl.load(x + i, i < size, 0.0)
    tl.store(output + i, val, i < size)


@triton.jit
def _atomic(x, hist, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    values = tl.load(x + i)
    tl.atomic_add(hist + (values & 15), 1, sem="relaxed")


@triton.jit
def _activation(x, output, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    values = tl.load(x + i)
    tl.store(output + i, tl.exp2(values) + tl.sqrt(tl.abs(values)))


@triton.jit
def _matrix(x, y, output, M: tl.constexpr, N: tl.constexpr, K: tl.constexpr):
    i = tl.arange(0, M)
    j = tl.arange(0, N)
    k = tl.arange(0, K)
    a = tl.load(x + i[:, None] * K + k[None, :])
    b = tl.load(y + k[:, None] * N + j[None, :])
    product = tl.dot(a, b, out_dtype=output.dtype.element_ty)
    tl.store(output + i[:, None] * N + j[None, :], product)


def workloads():
    """Yield real kernels and small deterministic NumPy fixtures."""
    rng = np.random.default_rng(8349)
    for n in (256, 509):
        a = rng.standard_normal(n, dtype=np.float32)
        b = rng.standard_normal(n, dtype=np.float32)
        # Follow the two launches and eight sentinel elements in test_masked_add.
        for iteration in range(2):
            storage = np.full(n + 8, np.inf, np.float32)
            expected = storage.copy()
            expected[:n] = a + b
            yield (f"add{n}_{iteration}", repo_add, ("*fp32", "*fp32", "*fp32", "i32"),
                   (a, b, (storage, expected), n), {"BLOCK": 128}, (triton.cdiv(n, 128),), 4, False)
            a, b = b, -a

    n = 509
    a = rng.integers(-128, 128, n).astype(np.float32) / 16
    b = rng.integers(-128, 128, n).astype(np.float32) / 16
    out = lambda ref: (np.full_like(ref, 45), ref)
    t = a * -2 + b
    ref = np.where(a > b, t, (t * 0.5 + a) + b)
    yield ("affine", _affine, ("*fp32", "*fp32", "*fp32", "i32"),
           (a, b, out(ref), n), {"BLOCK": 128}, (4,), 4, False)

    x = rng.integers(-(2**31), 2**31, n, dtype=np.int32)
    val = (x ^ (x >> 13)) * np.int32(7919) + (x << 5)
    yield ("integer", _bits, ("*i32", "*i32", "i32"),
           (x, out(np.where(x < 0, ~val, val)), n), {"BLOCK": 128}, (4,), 4, False)

    for dtype, ty in ((np.float32, "fp32"), (np.int32, "i32")):
        rows = rng.integers(-12, 12, (3, 193)).astype(dtype)
        yield ("reduce_" + ty, _rows, ("*" + ty, "*" + ty, "i32"),
               (rows, out(rows.sum(axis=1, dtype=dtype)), 193), {"BLOCK": 256}, (3,), 4, False)
    tile = rng.integers(-1000, 1000, (32, 32), dtype=np.int32)
    yield ("transpose", _transpose, ("*i32", "*i32"), (tile, out(tile.T.copy())),
           {"M": 32, "N": 32}, (1,), 4, True)
    for src, typ, dst, result in ((a, "fp32", "fp16", a.astype(np.float16)),
                                 (a.astype(np.float16), "fp16", "fp32", a),
                                 (a, "fp32", "i32", a.astype(np.int32)),
                                 (x, "i32", "fp32", x.astype(np.float32))):
        yield (typ + "_" + dst, _convert, ("*" + typ, "*" + dst, "i32"),
               (src, out(result), n), {"BLOCK": 256}, (2,), 4, True)
    vals = rng.integers(-32, 32, 512, dtype=np.int32)
    hist = np.bincount(vals & 15, minlength=16).astype(np.int32)
    yield ("atomic", _atomic, ("*i32", "*i32"),
           (vals, (np.zeros_like(hist), hist)), {"BLOCK": 128}, (4,), 4, False)
    vals = np.resize(np.array([-9, -4, -1, 0, 1, 4, 9], np.float32), 128)
    yield ("activation", _activation, ("*fp32", "*fp32"),
           (vals, out(np.exp2(vals) + np.sqrt(np.abs(vals)))), {"BLOCK": 128}, (1,), 4, False)
    for size, ty, dtype, target, acc in ((16, "fp16", np.float16, "fp32", np.float32),
                                          (32, "i8", np.int8, "i32", np.int32),
                                          (64, "fp16", np.float16, "fp32", np.float32)):
        x = rng.integers(-4, 4, (size, size)).astype(dtype)
        y = rng.integers(-4, 4, (size, size)).astype(dtype)
        expected = x.astype(acc) @ y.astype(acc)
        yield (f"dot_{ty}_{size}", _matrix, ("*" + ty, "*" + ty, "*" + target),
               (x, y, out(expected)), {"M": size, "N": size, "K": size},
               (1,), 1 if size == 16 else 4, True)

    yield from matrix_workloads()
    yield from operator_workloads()


def compile_case(case, arch, directory):
    _, kernel, signature, args, constants, grid, warps, aligned = case
    if kernel is repo_add:
        kernel = repo_add()
    types = dict(zip(kernel.arg_names[:len(signature)], signature, strict=True))
    types.update({k: "constexpr" for k in constants})
    attrs = {(n,): [["tt.divisibility", 16]] for n, t in enumerate(signature)
             if aligned and t.startswith("*")}
    src = ASTSource(kernel, signature=types, constexprs=constants, attrs=attrs)
    compiled = triton.compile(src, target=GPUTarget("cuda", arch, 32),
                              options={"num_warps": warps, "num_stages": 3})
    blob = compiled.asm["cubin"]
    abi = build_launch_abi(compiled.asm["ptx"], compiled.metadata._asdict(),
                           extract_params(blob, compiled.name))
    arena = Arena()
    # Reproduce the upstream PyTorch storage alignment for the one-launch
    # fixture, including its leading and trailing guard bytes.
    alignment = 256 if kernel is _single_writer else 128
    packed = []
    for arg in args:
        if isinstance(arg, tuple):
            initial, expected = arg
            packed.append(arena.buffer(initial.tobytes(), expected.tobytes(), alignment=alignment))
        elif isinstance(arg, np.ndarray):
            packed.append(arena.buffer(arg.tobytes(), alignment=alignment))
        else:
            packed.append(arg)
    desc = prepare(abi, arch, grid, packed, arena)
    desc.save(directory, blob, arena)
    return abi


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--arch", type=int, choices=(90, 100, 120), action="append")
    parser.add_argument("--mode", choices=("fast", "precise", "mechanism"), action="append")
    parser.add_argument("--backend", choices=("simd", "scalar", "llvm"))
    large_cases = (SINGLE_WRITER, *GEMM_CASES)
    parser.add_argument("--case", action="append",
                        help="select a workload by name. Large cases ("
                             + ", ".join(large_cases) + ") are opt-in and default to fast mode")
    parser.add_argument("--keep", type=Path, help="save cases for offline replay")
    parser.add_argument("--compile-only", action="store_true")
    args = parser.parse_args()
    if args.compile_only and not args.keep:
        parser.error("--compile-only requires --keep")
    cases = list(workloads())
    if SINGLE_WRITER in (args.case or ()):
        cases.append(single_writer_case())
    cases.extend(gemm_case(name) for name in GEMM_CASES if name in (args.case or ()))
    unknown = set(args.case or ()) - {c[0] for c in cases}
    if unknown:
        parser.error(f"unknown case(s) {sorted(unknown)}")
    passed = failed = compiled = 0
    with tempfile.TemporaryDirectory(prefix="semu-triton-") as tmp:
        for arch in args.arch or (90, 100, 120):
            for case in cases:
                name = case[0]
                if args.case and name not in args.case:
                    continue
                directory = (args.keep or Path(tmp)) / f"sm{arch}" / name
                try:
                    compile_case(case, arch, directory)
                    compiled += 1
                except Exception as exc:
                    print(f"FAIL sm{arch} {name} compile {exc}", flush=True)
                    failed += 1
                    continue
                if args.compile_only:
                    continue
                defaults = ("fast",) if name in large_cases else ("precise", "fast", "mechanism")
                for mode in args.mode or defaults:
                    extra = [f"--fast-backend={args.backend}"] if mode == "fast" and args.backend else []
                    if name in large_cases:
                        extra.append("--instruction-limit=100000000")
                    try:
                        report = replay(args.cli, directory, mode, extra)
                        passed += 1
                        detail = ""
                        if mode == "mechanism":
                            count = report["mechanism"]["hazard_count"]
                            detail = f" hazards={count} races={len(report['races'])}"
                        if mode == "fast":
                            stats = report["fast_stats"]
                            detail = (f" workers={report['workers']} simd={stats['simd_instructions']}"
                                      f" jit={stats['jit_instructions']}")
                        print(f"PASS sm{arch} {name} {mode}{detail}", flush=True)
                    except Exception as exc:
                        print(f"FAIL sm{arch} {name} {mode} {exc}", flush=True)
                        failed += 1
    print(f"compiled={compiled} passed={passed} failed={failed}")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
