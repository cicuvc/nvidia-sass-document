"""CUDA C++ WMMA probes for nvcc_matrix.py, no host or device runtime."""

from dataclasses import dataclass

import numpy as np

from semu.tests.matrix_fragments import encode


TYPES = {"f16": ("__half", np.float16), "bf16": ("__nv_bfloat16", np.uint16),
         "tf32": ("float", np.float32), "f32": ("float", np.float32),
         "f64": ("double", np.float64), "s8": ("signed char", np.int8),
         "u8": ("unsigned char", np.uint8), "s32": ("int", np.int32)}


def padded(matrix, ty, column_major):
    data = matrix.T if column_major else matrix
    dtype = np.dtype(TYPES[ty][1])
    # Pad each physical row and guard the gap with the same byte as
    # nvcc_matrix.Probe. Padding also keeps each stride 32-byte aligned.
    align = 32 // dtype.itemsize
    leading = (data.shape[1] // align + 1) * align
    raw = np.empty((len(data), leading), dtype)
    raw.view(np.uint8).fill(0x6d)
    if ty == "bf16":
        data = encode(data, ty)
    raw[:, :data.shape[1]] = data
    return raw


@dataclass(frozen=True)
class Wmma:
    m: int
    n: int
    k: int
    ty: str
    acc: str
    col_a: bool
    col_b: bool
    col_c: bool

    @property
    def name(self):
        return f"wmma_{self.ty}_{self.acc}_{self.m}x{self.n}x{self.k}"

    @property
    def step(self):
        # Start each K tile on a 32-byte boundary, even for int8.
        return max(self.k, 32 // np.dtype(TYPES[self.ty][1]).itemsize)

    def arrays(self):
        seed = 732 + self.m * self.n + self.k
        rng = np.random.default_rng(seed)
        m, n = self.m * 4, self.n * 4
        lo, hi = {"s8": (-128, 128), "u8": (0, 256)}.get(self.ty, (-4, 5))
        a = rng.integers(lo, hi, (m, 3 * self.step), np.int32)
        b = rng.integers(lo, hi, (3 * self.step, n), np.int32)
        c = rng.integers(-32, 33, (m, n), np.int32)
        d = c.copy()
        for start in range(0, 3 * self.step, self.step):
            d += a[:, start:start + self.k] @ b[start:start + self.k, :]
        x = padded(a, self.ty, self.col_a)
        y = padded(b, self.ty, self.col_b)
        z = padded(c, self.acc, self.col_c)
        out = padded(d, self.acc, not self.col_c)
        inputs = (x, y, z, *(v.shape[1] for v in (x, y, z, out)))
        return out, inputs

    def cuda(self):
        # Each CTA has four warps covering 2x2 output tiles. C and D
        # have opposite major orders. TF32 operands are exact integers.
        elem = TYPES[self.ty][0]
        acc = TYPES[self.acc][0]
        frag = "precision::tf32" if self.ty == "tf32" else elem
        a_layout = "col_major" if self.col_a else "row_major"
        b_layout = "col_major" if self.col_b else "row_major"
        c_layout, d_layout = (("mem_col_major", "mem_row_major") if self.col_c
                              else ("mem_row_major", "mem_col_major"))
        dims = f"{self.m}, {self.n}, {self.k}"
        return f"""
extern "C" __global__ void {self.name}(
    {acc}* out, const {elem}* a, const {elem}* b, const {acc}* c,
    int lda, int ldb, int ldc, int ldd) {{
    using namespace nvcuda::wmma;
    const int warp = threadIdx.x / 32;
    const int m = (2 * blockIdx.y + warp / 2) * {self.m};
    const int n = (2 * blockIdx.x + warp % 2) * {self.n};
    fragment<matrix_a, {dims}, {frag}, {a_layout}> lhs;
    fragment<matrix_b, {dims}, {frag}, {b_layout}> rhs;
    fragment<accumulator, {dims}, {acc}> sum;
    load_matrix_sync(sum, c + {'m + n * ldc' if self.col_c else 'm * ldc + n'}, ldc, {c_layout});
    #pragma unroll 1
    for (int k = 0; k < {3 * self.step}; k += {self.step}) {{
        load_matrix_sync(lhs, a + {'m + k * lda' if self.col_a else 'm * lda + k'}, lda);
        load_matrix_sync(rhs, b + {'k + n * ldb' if self.col_b else 'k * ldb + n'}, ldb);
        mma_sync(sum, lhs, rhs, sum);
    }}
    store_matrix_sync(out + {'m * ldd + n' if self.col_c else 'm + n * ldd'}, sum, ldd, {d_layout});
}}
"""


CASES = (
    Wmma(16, 16, 16, "f16", "f32", False, True, False),
    Wmma(16, 16, 16, "f16", "f16", True, False, True),
    Wmma(8, 32, 16, "f16", "f32", False, False, True),
    Wmma(32, 8, 16, "bf16", "f32", True, True, False),
    Wmma(16, 16, 8, "tf32", "f32", False, True, True),
    Wmma(8, 8, 4, "f64", "f64", True, False, False),
    Wmma(32, 8, 16, "u8", "s32", False, True, False),
    Wmma(8, 32, 16, "s8", "s32", False, True, True),
)


def source():
    headers = "#include <cuda_fp16.h>\n#include <cuda_bf16.h>\n#include <mma.h>\n"
    return headers + "".join(case.cuda() for case in CASES)
