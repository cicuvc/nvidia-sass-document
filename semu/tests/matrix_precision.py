#!/usr/bin/env python3
"""Offline numerical checks on Triton matrix reductions.

The reference uses exact binary64 powers of two and NumPy integer sums.
Precise and mechanism runs are byte-exact, fast runs may differ on the
marked FP32 output. This runs entirely on CPU. The reference itself is
checked against the archived H100 results before running any SM90 cases.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
from itertools import product
import json
from pathlib import Path
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tests.triton_matrix import _dot_transposed, _dot_scaled, shape_sweep  # noqa: E402
from semu.tools.triton_check import compile_case  # noqa: E402
from semu.tools.triton_replay import Launch, replay  # noqa: E402


def normalized(rng, ty, shape):
    """Generate nonzero normal operands, including exact TF32 encodings."""
    fraction, bias = {"fp16": (10, 15), "bf16": (7, 127), "fp32": (10, 127),
                      "fp8e4nv": (3, 7), "fp8e5": (2, 15)}[ty]
    exp = rng.integers(1 - bias if ty.startswith("fp8") else -10, 1, shape)
    mant = rng.integers(0, 1 << fraction, shape)
    sign = rng.integers(0, 2, shape)
    matrix = np.ldexp((1 - 2 * sign) * (1 + mant / (1 << fraction)), exp)
    if ty.startswith("fp8"):
        bits = ((sign << 7) | ((exp + bias) << fraction) | mant).astype(np.uint8)
    elif ty == "bf16":
        bits = (matrix.astype(np.float32).view(np.uint32) >> 16).astype(np.uint16)
    else:
        bits = matrix.astype(np.float16 if ty == "fp16" else np.float32)
    return bits, matrix


def reference(a, b, depth, *, emin=None):
    """25-bit FDA alignment and round-toward-zero per issued K group.

    frexp uses fractions in [0.5, 1), so convert to unbiased exponents.
    Alignment uses the sum of the two exponents before normalization of
    each product. Products have at most 22 significant bits. After scaling
    every fixed-point term has magnitude < 2**27, and there are <=33.
    For subnormal inputs emin specifies the format's minimum exponent.
    """
    c = np.zeros((len(a), len(b)), dtype=np.float32)
    for start in range(0, a.shape[1], depth):
        x = a[:, None, start:start + depth]
        y = b[None, :, start:start + depth]
        ex, ey = np.frexp(x)[1] - 1, np.frexp(y)[1] - 1
        if emin is not None:
            ex, ey = np.maximum(ex, emin), np.maximum(ey, emin)
        terms = np.where((x == 0) | (y == 0), -1024, ex + ey)
        ec = np.where(c == 0, -1024, np.maximum(-126, np.frexp(c)[1] - 1))
        e = np.maximum(terms.max(axis=2), ec)
        shift = 25 - e
        total = np.ldexp(x * y, shift[:, :, None]).astype(np.int64).sum(axis=2)
        total += np.ldexp(c.astype(np.float64), shift).astype(np.int64)
        exact = np.ldexp(total.astype(np.float64), -shift)
        c = exact.astype(np.float32)
        rounded_up = np.abs(c) > np.abs(exact)
        c[rounded_up] = np.nextafter(c[rounded_up], np.float32(0))
    return c


def calibrate(directory):
    """Recompute the three H100 samples from their checked input bytes."""
    from semu.tests.h100_reference import REFERENCE, input_digest, prepare_samples

    # Shapes and layout match the immutable archived kernels. A or B
    # stored column-major must be transposed back into operand rows.
    layouts = {"dot_fp16_64": (64, False, True),
               "dot_fp16_tn_64x64x32": (64, True, True),
               "dot_bf16_128x64x32": (128, False, False)}
    with np.load(REFERENCE) as archive:
        for path, _ in prepare_samples(directory):
            if path.name not in layouts:
                continue
            m, transpose_a, transpose_b = layouts.pop(path.name)
            desc = Launch.load(path)
            image = (path / "initial.bin").read_bytes()
            if input_digest(image, desc) != archive[path.name + "_sha256"].item():
                raise AssertionError(f"{path.name} H100 inputs differ")
            matrices = []
            for segment, rows, transposed in ((0, m, transpose_a), (1, 64, transpose_b)):
                off, size = desc.segments[segment]
                bits = np.frombuffer(image, "<u2", offset=off, count=size // 2)
                if "bf16" in path.name:
                    values = (bits.astype(np.uint32) << 16).view(np.float32)
                else:
                    values = bits.view("<f2")
                x = values.reshape(-1, rows).T if transposed else values.reshape(rows, -1)
                matrices.append(x.astype(np.float64))
            if reference(*matrices, 16).tobytes() != archive[path.name].tobytes():
                raise AssertionError(f"{path.name} FDA reference differs from H100")
    if layouts:
        raise AssertionError(f"missing H100 samples {list(layouts)}")
    print("H100 sample calibration matched")


def workloads(arch, sweep):
    types = ("fp8e4nv", "fp8e5")
    for i, (at, bt) in enumerate([("fp16", "fp16"), ("bf16", "bf16"), ("fp32", "fp32"),
                                  *product(types, repeat=2)]):
        rng = np.random.default_rng(89531 + i)
        m, n, k = (128 if i % 2 else 64), 64, 64
        transposed = i % 2 == 1
        a, x = normalized(rng, at, (m, k))
        b, y = normalized(rng, bt, (n, k))
        depth = 32 if at.startswith("fp8") else 8 if at == "fp32" else 16
        d = reference(x, y, depth)
        args = (a.T.copy() if transposed else a, b.T.copy() if transposed else b,
                (np.full_like(d, -99), d))
        case = (f"fda_{at}_{bt}_{m}x{n}x{k}", _dot_transposed,
                ("*" + at, "*" + bt, "*fp32"), args,
                dict(M=m, N=n, K=k, TRANSPOSE_A=transposed, TRANSPOSE_B=not transposed),
                (1,), m // 16, True)
        yield case, m * n * (k // depth)

    # Hopper expands the MX operands to BF16 with one reduction per
    # 16 terms. Blackwell consumes 32 terms and their E8M0 scales at once.
    for ty, fmt in (("fp8e4nv", "e4m3"), ("fp8e5", "e5m2")):
        m, n, k = 128, 64, 128
        rng = np.random.default_rng(821)
        a, x = normalized(rng, ty, (m, k))
        b, y = normalized(rng, ty, (n, k))
        ea = rng.integers(-2, 1, (m, k // 32))
        eb = rng.integers(-2, 1, (n, k // 32))
        depth = 16 if arch == 90 else 32
        d = reference(np.ldexp(x, np.repeat(ea, 32, axis=1)),
                      np.ldexp(y, np.repeat(eb, 32, axis=1)), depth)
        args = (a, b, (ea + 127).astype(np.uint8), (eb + 127).astype(np.uint8),
                (np.full_like(d, -99), d))
        case = (f"fda_mx_{ty}_{m}x{n}x{k}", _dot_scaled,
                ("*u8", "*u8", "*u8", "*u8", "*fp32"), args,
                dict(M=m, N=n, K=k, PACK=1, FMT=fmt), (1,), 4, True)
        yield case, m * n * (k // depth)

    if sweep:
        for case in shape_sweep():
            yield case, None


def check(args, directory):
    maximum = failures = total = 0
    for arch in args.arch or (90, 100, 120):
        for case, expected_outputs in workloads(arch, args.sweep):
            path = directory / f"sm{arch}" / case[0]
            compile_case(case, arch, path)
            if expected_outputs is not None:
                # Only the final buffer may differ. Shape tests additionally
                # use exact inputs and must pass byte-for-byte in every mode.
                last_buffer = len(case[3]) - 1
                desc = replace(Launch.load(path), fast_fp32=(last_buffer,))
                (path / "launch.json").write_text(json.dumps(asdict(desc), indent=2) + "\n")
            modes = [("precise", []), ("mechanism", [])]
            for backend in args.backend or ("scalar", "simd"):
                modes.append(("fast", [f"--fast-backend={backend}"]))
            for mode, flags in modes:
                total += 1
                try:
                    result = replay(args.cli, path, mode, flags)
                    if mode == "fast" and expected_outputs is not None:
                        if result["fast_stats"]["fast_fp_ops"] < expected_outputs:
                            raise AssertionError("fast path skipped matrix arithmetic")
                        data = result["fp32_comparison"]
                        error = data["max_absolute_error"]
                        maximum = max(maximum, error)
                        print(f"PASS sm{arch} {case[0]} {flags[0]} max_abs={error:.7g} "
                              f"unequal={data['unequal_values']}", flush=True)
                    elif mode == "mechanism" and expected_outputs is None:
                        hazards = result["mechanism"]["hazard_count"]
                        print(f"PASS sm{arch} {case[0]} hazards={hazards} "
                              f"races={len(result['races'])}", flush=True)
                except (AssertionError, RuntimeError) as error:
                    failures += 1
                    print(f"FAIL sm{arch} {case[0]} {mode} {flags} {error}", flush=True)
    print(f"{total - failures}/{total} matrix precision replays matched, max_abs={maximum:.8g}")
    if failures:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--arch", type=int, choices=(90, 100, 120), action="append")
    parser.add_argument("--backend", choices=("scalar", "simd", "llvm"), action="append")
    parser.add_argument("--sweep", action="store_true", help="add 68 layout cases per arch")
    parser.add_argument("--keep", type=Path, help="preserve cubins, inputs and references")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-fda-") as tmp:
        if not args.arch or 90 in args.arch:
            calibrate(Path(tmp) / "h100")
        check(args, args.keep or Path(tmp) / "cases")


if __name__ == "__main__":
    main()
