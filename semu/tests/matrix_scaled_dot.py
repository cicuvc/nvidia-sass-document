#!/usr/bin/env python3
"""Reproduce three cancellation cases from Triton 3.7.1 test_scaled_dot.

Compile three CUDA targets for CPU replay or inspect an unmodified --semu-dump.
The FDA model verifies every output. CPU PyTorch differences are reported
separately and never used to alter upstream tolerances or expected values.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import tempfile

import numpy as np
import torch
import triton
import triton.language as tl

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tests.matrix_precision import reference  # noqa: E402
from semu.tools.triton_check import compile_case  # noqa: E402
from semu.tools.triton_replay import Launch, replay  # noqa: E402


@dataclass(frozen=True)
class Case:
    m: int
    n: int
    k: int
    col_b: bool
    rhs: bool
    mx: str
    other: str
    coordinate: tuple[int, int]
    digest: str
    h100_output: str
    gb202_output: str | None = None

    @property
    def key(self):
        return (f"{self.m}-{self.n}-{self.k}-True-{self.col_b}-{self.rhs}-"
                f"{self.mx}-{self.other}-4-16-1")

    @property
    def half(self):
        return self.other == "fp16"


# SHA-256 over the physical A, B and scale bytes, in that order. Output
# hashes cover the complete row-major result from the upstream cubin on
# real devices. Only the third case differed between H100 and GB202.
CASES = (
    Case(32, 64, 128, False, False, "e4m3", "fp16", (20, 10),
         "9b077eb79a3c4d22f2ac9f8ec03a71b787fb8e84ee8ec1b9c95da39e103e30ab",
         "835d44f1aab8d4d70d22b05818eedb62256f2471f6dedf8779a9d84a210e9e24"),
    Case(128, 128, 64, True, False, "e2m1", "e5m2", (116, 127),
         "c8811a5ff80bfb1d76c460b43e40a6d88a1a55800163ea0e38ad7f4483c215fe",
         "f5f3b525413134efebaf53fb7892df518a342a9339cf087a8733707fa3d1325f"),
    Case(128, 128, 64, True, True, "e4m3", "fp16", (22, 41),
         "3b4d1f6cec69984dc209f97d5c128deba3e2b86ad795960d43d0b691ecb51164",
         "db62fb9665acde4d797326003a7efebbe19007625490c12b8543c70a3c6b8c48",
         "0d5bffb5461e0f6def0f0602691d300d97f61860ef906b38414874a4aeb6e71f"),
)


@triton.jit
def _one_sided_mx(x, y, scale, out, M: tl.constexpr, N: tl.constexpr, K: tl.constexpr,
                  BY_COL: tl.constexpr, RHS: tl.constexpr, MX: tl.constexpr, OTHER: tl.constexpr):
    m = tl.arange(0, M)
    n = tl.arange(0, N)
    k = tl.arange(0, K)
    if MX == "e2m1":
        ka = tl.arange(0, K // 2)
    else:
        ka = k
    a = tl.load(x + m[:, None] + ka[None, :] * M)
    if BY_COL:
        b = tl.load(y + k[:, None] + n[None, :] * K)
    else:
        b = tl.load(y + k[:, None] * N + n[None, :])
    blk = tl.arange(0, K // 32)
    if RHS:
        sc = tl.load(scale + n[:, None] * (K // 32) + blk[None, :])
        acc = tl.dot_scaled(a, None, OTHER, b, sc, MX)
    else:
        sc = tl.load(scale + m[:, None] * (K // 32) + blk[None, :])
        acc = tl.dot_scaled(a, sc, MX, b, None, OTHER)
    tl.store(out + m[:, None] * N + n[None, :], acc.to(tl.bfloat16))


def generate(case):
    gen = torch.Generator(device="cpu").manual_seed(0)

    def matrix(shape, fmt, col):
        physical = shape[::-1] if col else shape
        if fmt == "fp16":
            return torch.randn(physical, dtype=torch.float16, generator=gen).numpy().view(np.uint8)
        raw = torch.randint(256, physical, dtype=torch.uint8, generator=gen)
        if fmt != "e2m1":
            # Upstream replaces non-finite codes by a deterministic finite
            # sequence in logical row order, retaining the original sign.
            mask = 0x7c if fmt == "e5m2" else 0x7f
            v = raw.T if col else raw
            substitute = torch.arange(v.numel(), dtype=torch.uint8).reshape(shape) % mask
            v.copy_(torch.where((v & mask) == mask, substitute | (v & 128), v))
        return raw.numpy()

    fa, fb = (case.other, case.mx) if case.rhs else (case.mx, case.other)
    x = matrix((case.m, case.k // (2 if fa == "e2m1" else 1)), fa, True)
    y = matrix((case.k, case.n), fb, case.col_b)
    lo, hi = (124, 132) if case.half else (0, 143)
    scales = [torch.randint(lo, hi, (rows, case.k // 32), dtype=torch.uint8,
                            generator=gen).numpy() for rows in (case.m, case.n)]
    return x.ravel(), y.ravel(), scales[int(case.rhs)].ravel()


def unpack(raw, fmt):
    mant, bias, width = {"e2m1": (1, 1, 4), "e4m3": (3, 7, 8), "e5m2": (2, 15, 8)}[fmt]
    if fmt == "e2m1":
        raw = np.stack((raw & 15, raw >> 4), axis=-1).reshape(len(raw), -1)
    sign = 1 << (width - 1)
    exp = ((raw & (sign - 1)) >> mant).astype(np.int32)
    num = (raw & ((1 << mant) - 1)) + np.where(exp == 0, 0, 1 << mant)
    mag = np.ldexp(num, np.maximum(exp, 1) - bias - mant)
    return np.where(raw & sign, -mag, mag)


def bfloat_bits(values):
    bits = values.astype(np.float32).view(np.uint32)
    return ((bits + 0x7fff + ((bits >> 16) & 1)) >> 16).astype(np.uint16)


def widen(bits, half):
    if half:
        return bits.view(np.float16).astype(np.float64)
    return (bits.astype(np.uint32) << 16).view(np.float32).astype(np.float64)


def model(case, x, y, scales, arch=90):
    # Decode the physical input in NumPy, independently of the auxiliary
    # upcast kernel that the upstream test executes through the same CLI.
    if sha256(x.tobytes() + y.tobytes() + scales.tobytes()).hexdigest() != case.digest:
        raise AssertionError(f"inputs differ from the measured CPU seed for {case.key}")
    raw = y.reshape(case.n, -1) if case.rhs else x.reshape(-1, case.m).T
    mx = unpack(raw, case.mx)
    s = scales.reshape(len(raw), -1).repeat(32, axis=1).astype(np.int32)
    # The upcast kernel shifts the scale into the exponent field. Byte
    # zero creates +0. It does not represent 2**-127 on that path.
    scaled = mx * np.where(s == 0, 0.0, np.ldexp(1.0, s - 127))
    bits = scaled.astype(np.float16).view(np.uint16) if case.half else bfloat_bits(scaled)
    values = widen(bits, case.half)
    if case.rhs:
        a = x.view(np.float16).reshape(case.k, case.m).T.astype(np.float64)
        b = values
    else:
        a = values
        b = (y.view(np.float16).reshape(case.k, case.n).T.astype(np.float64)
             if case.half else unpack(y.reshape(case.n, case.k), case.other))

    # SM90 HMMA 32x64 uses two K16 issues per K32. At the first
    # coordinate the actual Ra/Rb pairs at PCs 0x1820, 0x1c40, ...
    # take alternating pairs. The RHS-scaled HMMA on SM120 has the
    # same order. The HGMMA/UMMA K16 groups are contiguous.
    if case.m == 32 or (arch == 120 and case.rhs):
        order = np.arange(case.k).reshape(-1, 8, 2, 2).swapaxes(1, 2).ravel()
    else:
        order = np.arange(case.k)
    fda = reference(a[:, order], b[:, order], 16, emin=-14 if case.half else -126)
    # tl.store receives c.to(tl.bfloat16) even for an FP16 output pointer.
    out = bfloat_bits(fda)
    if case.half:
        out = widen(out, False).astype(np.float16).view(np.uint16)
    # The three B200 outputs matched H100, including the cancellation
    # case that differs on GB202. See notes/sm100/data/b200/b200.jsonl.gz.
    digest = case.gb202_output if arch == 120 and case.gb202_output else case.h100_output
    if sha256(out.tobytes()).hexdigest() != digest:
        raise AssertionError(f"sm{arch} FDA differs from GPU reference for {case.key}")
    host_type = torch.float16 if case.half else torch.bfloat16
    cpu = torch.from_numpy(a.copy()).to(host_type) @ torch.from_numpy(b.copy()).to(host_type).T
    i, j = case.coordinate
    dot = math.fsum(a[i] * b[j])
    actual = widen(out, case.half)
    host = cpu.float().numpy()
    diff = np.abs(actual - host)
    atol, rtol = (2e-4, 0.02) if arch == 120 else (1e-5, 0.01)
    outside = np.count_nonzero(diff > atol + rtol * np.abs(host))
    print(f"sm{arch} {case.key} {case.coordinate} fsum={dot:.10g} FDA={fda[i,j]:.10g} "
          f"out={actual[i,j]:.10g} CPU={cpu[i,j].item():.10g} "
          f"outside_upstream_tolerance={outside}")
    return bits, out


def read_inputs(directory, arch):
    desc = Launch.load(directory)
    if desc.arch != arch:
        raise AssertionError(f"expected sm{arch} in {directory}")
    initial = (directory / "initial.bin").read_bytes()
    return [np.frombuffer(initial, np.uint8, size, off) for off, size in desc.segments[:-1]]


def dump_paths(directory, case):
    result = {}
    for origin in directory.glob("*/origin.json"):
        entry = json.loads(origin.read_text())
        if entry["test"].endswith(f"::test_scaled_dot[{case.key}]"):
            path = origin.parent
            name = Launch.load(path).kernel
            if name in result:
                raise ValueError(f"ambiguous {case.key} launch {name}")
            result[name] = path
    return result["dot_scale_kernel"], result["mxfp_upcast_kernel"]


def check_dump(directory, expected):
    desc = Launch.load(directory)
    off, size = desc.segments[-1]
    raw = bytearray((directory / "initial.bin").read_bytes())
    if expected.nbytes != size:
        raise AssertionError(f"wrong output size for {directory}")
    raw[off:off + size] = expected.tobytes()
    if raw != (directory / "expected.bin").read_bytes():
        raise AssertionError(f"captured result differs from independent model for {directory}")


def prepare_sample(case, arch, path):
    """Compile the cancellation fixture and return its actual launch ABI."""
    x, y, scales = generate(case)
    _, out = model(case, x, y, scales, arch)
    types = ["*u8", "*u8", "*u8", "*fp16" if case.half else "*bf16"]
    if case.half:
        types[0 if case.rhs else 1] = "*fp16"
    values = (x, y, scales, (np.full_like(out, 0xdead), out))
    constants = dict(M=case.m, N=case.n, K=case.k, BY_COL=case.col_b,
                     RHS=case.rhs, MX=case.mx, OTHER=case.other)
    return compile_case((case.key, _one_sided_mx, types, values, constants, (1,), 4, True),
                        arch, path)


def check(args, base, arch):
    for case in CASES:
        if args.dump:
            path, upcast = dump_paths(args.dump, case)
            x, mid, last = read_inputs(path, arch)
            y, scales = (mid, last) if case.rhs else (last, mid)
            raw, scale_input = read_inputs(upcast, arch)
            source = y if case.rhs else x.reshape(-1, case.m).T.ravel()
            if not np.array_equal(raw, source) or not np.array_equal(scale_input, scales):
                raise AssertionError(f"inconsistent inputs for {case.key}")
            bits, out = model(case, x, y, scales, arch)
            check_dump(upcast, bits)
            check_dump(path, out)
            paths = [upcast, path]
        else:
            path = base / case.key
            prepare_sample(case, arch, path)
            paths = [path]
        for mode in ("precise", "mechanism"):
            for item in paths:
                replay(args.cli, item, mode)
        print(f"PASS {case.m * case.n} outputs in precise and mechanism")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--arch", type=int, choices=(90, 100, 120))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dump", type=Path, help="inspect an existing upstream --semu-dump")
    group.add_argument("--keep", type=Path, help="save generated replay data")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-scaled-") as tmp:
        if args.dump:
            first, _ = dump_paths(args.dump, CASES[0])
            check(args, Path(tmp), args.arch or Launch.load(first).arch)
        else:
            for arch in [args.arch] if args.arch else [90, 100, 120]:
                check(args, (args.keep or Path(tmp)) / f"sm{arch}", arch)


if __name__ == "__main__":
    main()
