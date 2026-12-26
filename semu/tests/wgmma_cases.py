"""Hopper CUDA inline-PTX pipelines for nvcc_matrix.py (CPU replay only)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from semu.tests.ptx_matrix import BITS, encode, fragment, sparsify


def shared_words(x, ty):
    # K-major, no swizzle. Successive 16-byte lines of one row are
    # separated by all other rows. The descriptor uses SBO=8, LBO=M/N.
    dtype = {8: np.uint8, 16: np.uint16, 32: np.uint32}[BITS[ty]]
    data = encode(x, ty).astype(dtype).view(np.uint32)
    return data.reshape(len(x), -1, 4).transpose(1, 0, 2).copy()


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

    @property
    def name(self):
        suffix = "_rs" if self.rs else "_ss"
        if self.sparse:
            suffix += "_sp"
        if self.half:
            suffix += "_f16"
        return f"wg_{self.a}_{self.b}_n{self.n}{suffix}"

    @property
    def k(self):
        return (512 if self.sparse else 256) // BITS[self.a]

    @property
    def selector(self):
        return int(self.sparse and BITS[self.a] != 8)

    @property
    def integer(self):
        return self.a in ("s8", "u8")

    def vectors(self):
        rng = np.random.default_rng(30 + self.n)
        a = rng.integers(0 if self.a == "u8" else -3, 4, (64, 256 // BITS[self.a]), np.int32)
        b = rng.integers(0 if self.b == "u8" else -3, 4, (self.n, self.k), np.int32)
        raw_a = (np.concatenate([fragment(x, self.a) for x in np.split(a, 4)])
                 if self.rs else shared_words(a, self.a))
        raw_b = shared_words(b, self.b)
        inputs = (raw_a, raw_b)
        if self.sparse:
            blocks = [sparsify(x, self.a, rng) for x in np.split(a, 4)]
            a = np.concatenate([dense for dense, _ in blocks]).reshape(64, self.k)
            meta = np.concatenate([words for _, words in blocks]).reshape(-1, 4)
            inputs += (np.roll(meta, 2 * self.selector, axis=1),)

        # Scatter 64xN back to 128 thread fragments. Each warp owns
        # 16 rows and each lane contributes two columns per 8-column tile.
        acc = (a @ b.T) * self.groups * 2 * (-1 if self.negate_b else 1)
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
        lines = [
            f'extern "C" __global__ void {self.name}({out}* dst, const unsigned* a, '
            f'const unsigned* b{suffix}) {{',
            "    unsigned t = threadIdx.x;",
            f"    __shared__ __align__(128) unsigned sb[{words_b}];",
            f"    for (unsigned i = t; i < {words_b}; i += 128) sb[i] = b[i];",
            f"    auto db = (__cvta_generic_to_shared(sb) >> 4) | ({self.n}ull << 16) | (8ull << 32);",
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
                "    auto da = (__cvta_generic_to_shared(sa) >> 4) | (64ull << 16) | (8ull << 32);",
            ])
            src.append('"l"(da)')
            ra = f"%{d}"
        inputs = f"{ra}, %{d + len(src)}"
        src.append('"l"(db)')
        if self.sparse:
            inputs += f", %{d + len(src)}, {self.selector}"
            src.append('"r"(metadata[t])')
        flags = "" if self.integer else f", 1, {-1 if self.negate_b else 1}"
        if self.a in ("bf16", "f16"):
            flags += ", 0" if self.rs else ", 0, 0"
        lines.extend([
            "    __syncthreads();",
            f"    {out} d[{d}] = {{}};",
            '    asm volatile("wgmma.fence.sync.aligned;" ::: "memory");',
        ])
        op = "wgmma.mma_async" + (".sp" if self.sparse else "")
        op += f".sync.aligned.m64n{self.n}k{self.k}.{dtype}.{self.a}.{self.b}"
        dest = "{" + ", ".join(f"%{i}" for i in range(d)) + "}"
        constraint = ", ".join(f'"+{reg}"(d[{i}])' for i in range(d))
        for group in range(self.groups):
            for issue in range(2):
                accumulate = int(group != 0 or issue != 0)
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
    Pipeline(48, "u8", "s8"),
    Pipeline(128, "s8", "u8", rs=True, sparse=True),
)
