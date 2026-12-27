"""Hopper CUDA inline-PTX pipelines for nvcc_matrix.py and the SM90 collector."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from semu.tests.matrix_fragments import BITS, fragment, shared_words, sparsify


@dataclass(frozen=True)
class Pipeline:
    n: int
    a: str
    b: str
    rs: bool = False
    sparse: bool = False
    half: bool = False
    negate_b: bool = False
    groups: int = 2
    transpose_a: bool = False
    transpose_b: bool = False
    negate_a: bool = False
    saturate: bool = False

    @property
    def name(self):
        suffix = "_rs" if self.rs else "_ss"
        if self.sparse:
            suffix += "_sp"
        if self.half:
            suffix += "_f16"
        if self.transpose_a:
            suffix += "_ta"
        if self.transpose_b:
            suffix += "_tb"
        if self.saturate:
            suffix += "_sat"
        return f"wg_{self.a}_{self.b}_n{self.n}{suffix}"

    @property
    def k(self):
        return (512 if self.sparse else 256) // BITS[self.a]

    @property
    def selector(self):
        return int(self.sparse and BITS[self.a] != 8)

    @property
    def integer(self):
        return self.a in ("s8", "u8", "b1")

    @property
    def initial(self):
        # Choose both sides of the signed range across the SAT probes.
        return -0x7ffffff0 if self.a == "s8" else 0x7ffffff0

    def vectors(self):
        rng = np.random.default_rng(30 + self.n)

        def values(ty, shape):
            low, high = {"u8": (0, 4), "b1": (0, 2)}.get(ty, (-3, 4))
            return rng.integers(low, high, shape, np.int32)

        a = values(self.a, (64, 256 // BITS[self.a]))
        b = values(self.b, (self.n, self.k))
        raw_a = (np.concatenate([fragment(x, self.a) for x in np.split(a, 4)])
                 if self.rs else shared_words(a.T.copy() if self.transpose_a else a, self.a))
        raw_b = shared_words(b.T.copy() if self.transpose_b else b, self.b)
        inputs = (raw_a, raw_b)
        if self.sparse:
            blocks = [sparsify(x, self.a, rng, self.selector) for x in np.split(a, 4)]
            a = np.concatenate([dense for dense, _ in blocks]).reshape(64, self.k)
            inputs += (np.concatenate([words for _, words in blocks]),)

        # Scatter 64xN back to 128 thread fragments. Each warp owns
        # 16 rows and each lane contributes two columns per 8-column tile.
        acc = (a @ b.T) * self.groups * 2 * (-1 if self.negate_b != self.negate_a else 1)
        if self.saturate:
            acc = np.clip(acc.astype(np.int64) + self.initial, -(1 << 31), (1 << 31) - 1)
        dtype = np.int32 if self.integer else np.float16 if self.half else np.float32
        ref = acc.reshape(4, 2, 8, -1, 4, 2).transpose(0, 2, 4, 3, 1, 5)
        return ref.reshape(128, -1).astype(dtype), inputs

    def cuda(self):
        d = self.n // (4 if self.half else 2)
        dtype = "s32" if self.integer else "f16" if self.half else "f32"
        out = "float" if dtype == "f32" else "unsigned"
        reg = "f" if dtype == "f32" else "r"
        suffix = ", const unsigned* metadata" if self.sparse else ""
        words_b = self.n * (16 if self.sparse else 8)
        # In a no-swizzle MN-major tile each 16-byte line advances by
        # one K row. Eight such lines occupy the LBO interval, and
        # adjacent MN blocks are separated by all K rows.
        ka = self.k // (1 + self.sparse)
        la, sa = (8, ka) if self.transpose_a else (64, 8)
        lb, sb = (8, self.k) if self.transpose_b else (self.n, 8)
        lines = [
            f'extern "C" __global__ void {self.name}({out}* dst, const unsigned* a, '
            f'const unsigned* b{suffix}) {{',
            "    unsigned t = threadIdx.x;",
            f"    __shared__ __align__(128) unsigned sb[{words_b}];",
            f"    for (unsigned i = t; i < {words_b}; i += 128) sb[i] = b[i];",
            f"    auto db = (__cvta_generic_to_shared(sb) >> 4) | ({lb}ull << 16) | ({sb}ull << 32);",
        ]
        src = []
        if self.rs:
            lines.append("    auto av = reinterpret_cast<const uint4*>(a)[t];")
            src.extend(f'"r"(av.{v})' for v in 'xyzw')
            ra = "{" + ", ".join(f"%{d + i}" for i in range(4)) + "}"
        else:
            lines.extend([
                "    __shared__ __align__(128) unsigned sa[512];",
                "    for (unsigned i = t; i < 512; i += 128) sa[i] = a[i];",
                f"    auto da = (__cvta_generic_to_shared(sa) >> 4) | ({la}ull << 16) | ({sa}ull << 32);",
            ])
            src.append('"l"(da)')
            ra = f"%{d}"
        inputs = f"{ra}, %{d + len(src)}"
        src.append('"l"(db)')
        if self.sparse:
            inputs += f", %{d + len(src)}, {self.selector}"
            src.append('"r"(metadata[t])')
        flags = "" if self.integer else f", {-1 if self.negate_a else 1}, {-1 if self.negate_b else 1}"
        if self.a in ("bf16", "f16"):
            if not self.rs:
                flags += f", {int(self.transpose_a)}"
            flags += f", {int(self.transpose_b)}"
        lines.extend([
            '    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");',
            "    __syncthreads();",
            f"    {out} d[{d}] = {{}};",
        ])
        if self.saturate:
            lines.append(f"    for (unsigned j = 0; j < {d}; ++j) d[j] = {self.initial & 0xffffffff}u;")
        lines.append('    asm volatile("wgmma.fence.sync.aligned;" ::: "memory");')
        op = "wgmma.mma_async" + (".sp" if self.sparse else "")
        op += f".sync.aligned.m64n{self.n}k{self.k}.{dtype}.{self.a}.{self.b}"
        if self.saturate:
            op += ".satfinite"
        if self.a == "b1":
            op += ".and.popc"
        dest = "{" + ", ".join(f"%{i}" for i in range(d)) + "}"
        constraint = ", ".join(f'"+{reg}"(d[{i}])' for i in range(d))
        for group in range(self.groups):
            for issue in range(2):
                accumulate = int(self.saturate or group != 0 or issue != 0)
                lines.extend([
                    f'    asm volatile("{op} {dest}, {inputs}, {accumulate}{flags};"',
                    f'                 : {constraint} : {", ".join(src)} : "memory");',
                ])
            lines.append('    asm volatile("wgmma.commit_group.sync.aligned;" ::: "memory");')
            if group >= 1:
                lines.append('    asm volatile("wgmma.wait_group.sync.aligned 1;" ::: "memory");')
        lines.extend([
            '    asm volatile("wgmma.wait_group.sync.aligned 0;" ::: "memory");',
            "    #pragma unroll",
            f"    for (unsigned j = 0; j < {d}; ++j) dst[t * {d} + j] = d[j];",
            "}",
        ])
        return "\n".join(lines) + "\n"


PIPELINES = (
    Pipeline(8, "tf32", "tf32"),
    Pipeline(24, "tf32", "tf32", rs=True, negate_b=True),
    Pipeline(48, "tf32", "tf32", sparse=True),
    Pipeline(64, "tf32", "tf32", rs=True, sparse=True),
    Pipeline(32, "f16", "f16", half=True, sparse=True),
    Pipeline(96, "bf16", "bf16", rs=True, sparse=True),
    Pipeline(128, "e4m3", "e5m2", groups=4),
    Pipeline(192, "e5m2", "e4m3", rs=True, negate_b=True),
    Pipeline(256, "e5m2", "e5m2", sparse=True),
    Pipeline(64, "e4m3", "e5m2", rs=True, sparse=True, half=True),
    Pipeline(8, "f16", "f16", transpose_a=True, negate_a=True),
    Pipeline(24, "f16", "f16", half=True, transpose_b=True, negate_b=True),
    Pipeline(80, "bf16", "bf16", transpose_a=True, transpose_b=True, negate_a=True),
    Pipeline(48, "f16", "f16", rs=True, transpose_b=True, negate_a=True),
    Pipeline(176, "bf16", "bf16", rs=True, sparse=True, transpose_b=True, negate_a=True),
    Pipeline(112, "f16", "f16", sparse=True, transpose_a=True, transpose_b=True, negate_b=True),
    Pipeline(72, "e4m3", "e4m3", rs=True, negate_a=True),
    Pipeline(40, "tf32", "tf32", negate_a=True),
    Pipeline(48, "u8", "s8"),
    Pipeline(128, "s8", "u8", rs=True, sparse=True),
    Pipeline(16, "u8", "u8", saturate=True),
    Pipeline(64, "s8", "u8", rs=True, sparse=True, saturate=True),
    Pipeline(64, "b1", "b1"),
    Pipeline(128, "b1", "b1", rs=True),
)
