"""Uniform and immediate operands common in the SM90 libtorch inventory."""
import math
import struct

from semu.tools.h800.compiler import compile_cuda
from semu.tools.triton_replay import Arena, Launch

CUDA = r"""
extern "C" __global__ void indices(const unsigned* input, unsigned* output,
                                  unsigned m, unsigned shift) {
    unsigned i = threadIdx.x;
    unsigned x = input[2*i], y = input[2*i+1];
    __shared__ unsigned tile[32];
    tile[i] = x ^ m;
    __syncthreads();
    unsigned* out = output + 12*i;
    unsigned long long product = (unsigned long long)y * m + x;
    out[0] = x >> shift;
    out[1] = __umulhi(x, m);
    out[2] = (x & m) ^ y;
    out[3] = x < y ? x : y;
    out[4] = (x + shift) > y ? (x + shift) : y;
    out[5] = tile[3];
    out[6] = (unsigned)product;
    out[7] = (unsigned)(product >> 32);
    out[8] = m + shift;
    out[9] = m < shift ? x : y;
    out[10] = __funnelshift_r(x, y, m);
    out[11] = __clz(x | 1u);
}

extern "C" __global__ void single(const float* input, float* output, float c) {
    unsigned i = threadIdx.x;
    float x = input[2*i], y = input[2*i+1];
    float* out = output + 8*i;
    out[0] = __fmaf_rn(x, y, 0.375f);
    out[1] = x * 1.625f;
    out[2] = y + 0.375f;
    out[3] = x < 1.25f ? y : -3.125f;
    out[4] = __fmaf_rn(x, c, y);
    out[5] = rintf(x);
    out[6] = x > y ? 1.0f : 0.0f;
    out[7] = __fdiv_rn(x, y);
}

extern "C" __global__ void dual(const double* input, double* output, double c) {
    unsigned i = threadIdx.x;
    double x = input[2*i], y = input[2*i+1];
    double* out = output + 10*i;
    out[0] = __fma_rn(x, y, c);
    out[1] = __fma_rn(x, c, y);
    out[2] = __fma_rn(x, y, 0.375);
    out[3] = __fma_rn(x, 1.625, y);
    out[4] = x + 0.375;
    out[5] = y * 1.625;
    out[6] = x < y ? x : y;
    out[7] = x > 1.25 ? y : x;
    out[8] = x <= c ? x : y;
    out[9] = __ddiv_rn(x, y);
}
"""


def samples():
    m, shift, mask = 0x9e3779b9, 7, 0xffffffff
    pairs = [(i * 0x512cf6ad & mask, (31 - i) * 0x2545f491 & mask) for i in range(32)]
    values = []
    for x, y in pairs:
        product = y * m + x
        values.extend((x >> shift, (x*m) >> 32, (x & m) ^ y, min(x, y),
                       max((x + shift) & mask, y), pairs[3][0] ^ m, product & mask,
                       product >> 32, m + shift, y, (((y << 32) | x) >> (m & 31)) & mask,
                       32 - (x | 1).bit_length()))
    yield "indices", "I", pairs, values, struct.pack("<II", m, shift)

    # Finite, nonzero, normal operands. Products and sums are exact dyadics.
    # Division is rounded once on storing to the destination width.
    pairs = [((2*i - 31) / 8, (5 + i % 7) / 8) for i in range(32)]
    c = 0.875
    floats, doubles = [], []
    for x, y in pairs:
        floats.extend((x*y + 0.375, x*1.625, y + 0.375, y if x < 1.25 else -3.125,
                       x*c + y, math.copysign(round(x), x), float(x > y), x/y))
        doubles.extend((x*y + c, x*c + y, x*y + 0.375, x*1.625 + y, x + 0.375, y*1.625,
                        min(x, y), y if x > 1.25 else x, x if x <= c else y, x/y))
    yield "single", "f", pairs, floats, struct.pack("<f", c)
    yield "dual", "d", pairs, doubles, struct.pack("<d", c)


def prepare(builder, tmp, args):
    blob = compile_cuda(args.nvrtc, CUDA)
    for name, fmt, pairs, values, extra in samples():
        arena = Arena()
        src = arena.buffer(b"".join(struct.pack("<2" + fmt, *pair) for pair in pairs)).offset
        result = struct.pack(f"<{len(values)}{fmt}", *values)
        dst = arena.buffer(b"\xdd" * len(result), result).offset
        params = struct.pack("<QQ", src, dst) + extra
        launch = Launch(90, name, (1, 1, 1), (32, 1, 1), (1, 1, 1), 0,
                        params.hex(), arena.segments, len(arena.before))
        builder.add("arithmetic/" + name, launch, blob, arena.before, arena.expected,
                    ptrs=[0, 8], origin="Python")
