"""Opt-in, multi-CTA GEMMs for end-to-end, CPU-only simulator checks."""
import numpy as np
import triton
import triton.language as tl

from semu.tests.triton_matrix import encode


@triton.jit
def _tiled_gemm(a, b, c, N: tl.constexpr, K: tl.constexpr,
                BM: tl.constexpr, BN: tl.constexpr, BK: tl.constexpr):
    rows = tl.program_id(0) * BM + tl.arange(0, BM)
    cols = tl.program_id(1) * BN + tl.arange(0, BN)
    depth = tl.arange(0, BK)
    acc = tl.zeros((BM, BN), tl.float32)
    for lo in tl.range(0, K, BK):
        x = tl.load(a + rows[:, None] * K + lo + depth[None, :])
        y = tl.load(b + cols[:, None] * K + lo + depth[None, :])
        acc = tl.dot(x, tl.trans(y), acc)
    tl.store(c + rows[:, None] * N + cols[None, :], acc)


GEMM_CASES = {
    "gemm_fp16_512x512x256": ("fp16", 512, 512, 256),
    "gemm_bf16_512x512x256": ("bf16", 512, 512, 256),
    "gemm_fp8e4nv_512x512x256": ("fp8e4nv", 512, 512, 256),
    "gemm_fp16_1024x1024x512": ("fp16", 1024, 1024, 512),
}


def gemm_case(name):
    kind, m, n, k = GEMM_CASES[name]
    bm, bn, bk = 128, 128, 64
    assert not (m % bm or n % bn or k % bk)
    rng = np.random.default_rng(301)
    a = rng.integers(-4, 5, (m, k), np.int32)
    b = rng.integers(-4, 5, (n, k), np.int32)
    # These integers encode exactly even in E4M3. Every partial sum is
    # bounded by 16 * K, so the FP32 reference is independent of BLAS order.
    expected = a.astype(np.float32) @ b.astype(np.float32).T
    return (name, _tiled_gemm, ("*" + kind, "*" + kind, "*fp32"),
            (encode(a, kind), encode(b, kind), (np.full_like(expected, 23), expected)),
            dict(N=n, K=k, BM=bm, BN=bn, BK=bk), (m // bm, n // bn), 4, True)
