"""Offline matrix cases for semu/tools/triton_check.py.

The inputs use small signed integers and powers of two. All exact real
intermediates fit the target accumulator, even on the software fallback
for block-scaled dots. This isolates addressing, fragment routing, type
selection and synchronization errors from rounding differences.
"""

import numpy as np
import triton
import triton.language as tl


@triton.jit
def _dot_transposed(x, y, out, M: tl.constexpr, N: tl.constexpr, K: tl.constexpr,
                    TRANSPOSE_A: tl.constexpr, TRANSPOSE_B: tl.constexpr):
    m = tl.arange(0, M)
    n = tl.arange(0, N)
    k = tl.arange(0, K)
    if TRANSPOSE_A:
        a = tl.trans(tl.load(x + k[:, None] * M + m[None, :]))
    else:
        a = tl.load(x + m[:, None] * K + k[None, :])
    if TRANSPOSE_B:
        b = tl.trans(tl.load(y + n[:, None] * K + k[None, :]))
    else:
        b = tl.load(y + k[:, None] * N + n[None, :])
    value = tl.dot(a, b, out_dtype=out.dtype.element_ty)
    tl.store(out + m[:, None] * N + n[None, :], value)


@triton.jit
def _dot_scaled(x, y, scale_a, scale_b, out, M: tl.constexpr, N: tl.constexpr,
                K: tl.constexpr, PACK: tl.constexpr, FMT: tl.constexpr):
    m = tl.arange(0, M)
    n = tl.arange(0, N)
    k = tl.arange(0, K // PACK)
    blocks = tl.arange(0, K // 32)
    a = tl.load(x + m[:, None] * (K // PACK) + k[None, :])
    b = tl.load(y + n[:, None] * (K // PACK) + k[None, :])
    sa = tl.load(scale_a + m[:, None] * (K // 32) + blocks[None, :])
    sb = tl.load(scale_b + n[:, None] * (K // 32) + blocks[None, :])
    value = tl.dot_scaled(a, sa, FMT, tl.trans(b), sb, FMT)
    tl.store(out + m[:, None] * N + n[None, :], value)


def encode(values, kind):
    """Encode integers from -4 through 4 without requiring ml_dtypes."""
    if kind == "bf16":
        return (values.astype(np.float32).view(np.uint32) >> 16).astype(np.uint16)
    if kind in ("fp16", "fp32", "fp64", "i8"):
        return values.astype({"fp16": np.float16, "fp32": np.float32,
                              "fp64": np.float64, "i8": np.int8}[kind])
    codes = {"fp8e4nv": (0, 0x38, 0x40, 0x44, 0x48),
             "fp8e5": (0, 0x3c, 0x40, 0x42, 0x44),
             "fp4": (0, 2, 4, 5, 6)}
    positive = np.array(codes[kind], np.uint8)[np.abs(values)]
    sign = (values < 0).astype(np.uint8) * (8 if kind == "fp4" else 128)
    bits = positive | sign
    if kind == "fp4":
        bits = bits[:, ::2] | (bits[:, 1::2] << 4)
    return bits


def dense_case(name, a_type, b_type, m, n, k, warps, ta, tb, seed):
    rng = np.random.default_rng(seed)
    a = rng.integers(-4, 5, (m, k), np.int32)
    b = rng.integers(-4, 5, (k, n), np.int32)
    result_type, dtype = {"i8": ("i32", np.int32), "fp64": ("fp64", np.float64)}.get(
        a_type, ("fp32", np.float32))
    ref = (a @ b).astype(dtype)
    inputs = (encode(a.T.copy() if ta else a, a_type),
              encode(b.T.copy() if tb else b, b_type))
    return (name, _dot_transposed, ("*" + a_type, "*" + b_type, "*" + result_type),
            (*inputs, (np.full_like(ref, 45), ref)),
            dict(M=m, N=n, K=k, TRANSPOSE_A=ta, TRANSPOSE_B=tb), (1,), warps, True)


def scaled_case(name, kind, m, n, k, warps, seed):
    fmt, pack = {"fp4": ("e2m1", 2), "fp8e4nv": ("e4m3", 1), "fp8e5": ("e5m2", 1)}[kind]
    rng = np.random.default_rng(seed)
    a = rng.integers(-4, 5, (m, k), np.int32)
    b = rng.integers(-4, 5, (k, n), np.int32)
    ea = rng.integers(-1, 2, (m, k // 32), np.int8)
    eb = rng.integers(-1, 2, (n, k // 32), np.int8)
    left = np.ldexp(a.astype(np.float32), np.repeat(ea, 32, axis=1))
    right = np.ldexp(b.astype(np.float32), np.repeat(eb.T, 32, axis=0))
    ref = left @ right
    return (name, _dot_scaled, ("*u8", "*u8", "*u8", "*u8", "*fp32"),
            (encode(a, kind), encode(b.T.copy(), kind),
             (ea.astype(np.int16) + 127).astype(np.uint8),
             (eb.astype(np.int16) + 127).astype(np.uint8),
             (np.full_like(ref, 45), ref)),
            dict(M=m, N=n, K=k, PACK=pack, FMT=fmt), (1,), warps, True)


def workloads():
    # Two Hopper warpgroups for BF16. FP64 also exercises scalar FP64
    # lowering on architectures where Triton doesn't select DMMA.
    for name, a_type, b_type, m, n, k, warps, transpose_a in (
        ("bf16", "bf16", "bf16", 128, 64, 32, 8, False),
        ("tf32", "fp32", "fp32", 64, 64, 32, 4, False),
        ("int8", "i8", "i8", 64, 64, 32, 4, False),
        ("fp64", "fp64", "fp64", 16, 16, 32, 1, False),
        ("mixed_fp8", "fp8e4nv", "fp8e5", 64, 64, 32, 4, False),
        ("fp16_tn", "fp16", "fp16", 64, 64, 32, 4, True),
    ):
        yield dense_case(f"dot_{name}_{m}x{n}x{k}", a_type, b_type, m, n, k, warps,
                         transpose_a, not transpose_a, 694)

    # M128 triggers native tcgen05 with TMEM-resident MX scales on SM100.
    # SM120 uses warp QMMA.SF/OMMA.SF, SM90 upconverts to BF16 first.
    for kind in ("fp4", "fp8e4nv"):
        yield scaled_case(f"dot_mx{kind}_128x64x128", kind, 128, 64, 128, 4, 694)


def shape_sweep():
    """Optional 68-case layout and tile sweep per architecture.

    Rotate through the four independent transpose combinations for each
    type. Include cases with multiple warpgroups and 1 to 8 warps per CTA.
    """
    shapes = ((64, 16, 128, 4), (64, 128, 32, 4), (128, 256, 32, 8),
              (256, 128, 64, 8), (32, 64, 64, 2), (128, 128, 64, 4),
              (128, 32, 128, 4), (128, 64, 128, 8), (64, 64, 64, 4), (16, 32, 64, 1))
    for i, (m, n, k, warps) in enumerate(shapes):
        for j, ty in enumerate(("fp16", "bf16", "fp32", "fp8e4nv", "i8")):
            ta, tb = divmod((i + j) % 4, 2)
            name = f"dense_{ty}_{m}x{n}x{k}x{warps}_{ta}{tb}"
            other = "fp8e5" if ty == "fp8e4nv" else ty
            yield dense_case(name, ty, other, m, n, k, warps, bool(ta), bool(tb), 182)
    for m, n, k, warps in ((64, 32, 128, 4), (128, 128, 128, 4), (128, 256, 128, 8),
                           (128, 64, 256, 4), (256, 64, 128, 8), (64, 64, 128, 4)):
        for ty in ("fp4", "fp8e4nv", "fp8e5"):
            name = f"mx_{ty}_{m}x{n}x{k}x{warps}"
            yield scaled_case(name, ty, m, n, k, warps, 215)
