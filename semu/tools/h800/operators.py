"""Small CUDA operator controls with host-computed references."""
import struct

from semu.tests import ptx_fp64
from semu.tools.h800.compiler import compile_cuda
from semu.tools.triton_replay import Arena, Launch

CUDA = r"""
extern "C" __global__ void warp_ops(const unsigned* src, unsigned* out) {
    unsigned t = threadIdx.x, x = src[t], y = src[31 - t];
    unsigned key = x & 7u;
    int same;
    unsigned matches = __match_any_sync(0xffffffff, key);
    unsigned all = __match_all_sync(0xffffffff, key, &same);
    unsigned mask = __ballot_sync(0xffffffff, x & 1u);
    unsigned dot, transposed;
    asm("dp4a.u32.u32 %0, %1, %2, %3;" : "=r"(dot) : "r"(x), "r"(y), "r"(t));
    asm("movmatrix.sync.aligned.m8n8.trans.b16 %0, %1;" : "=r"(transposed) : "r"(x));
    unsigned* dst = out + t * 10;
    dst[0] = matches;
    dst[1] = all;
    dst[2] = same;
    dst[3] = mask;
    dst[4] = __popc(x);
    dst[5] = __clz(x);
    dst[6] = __brev(x);
    dst[7] = dot;
    dst[8] = transposed;
    dst[9] = __shfl_xor_sync(0xffffffff, x, 5);
}

extern "C" __global__ void shared_bins(const unsigned* src, unsigned* out) {
    __shared__ unsigned bins[32];
    unsigned t = threadIdx.x;
    if (t < 32) bins[t] = t;
    __syncthreads();
    atomicAdd(bins + (src[t] & 31), 1u);
    __syncthreads();
    if (t < 32) out[t] = bins[t];
}

extern "C" __global__ void masked_bins(const unsigned* src, unsigned* out) {
    __shared__ unsigned bins[8];
    unsigned t = threadIdx.x;
    if (t < 8) bins[t] = 0xfffffffdu;
    __syncthreads();
    if (src[t] & 1u) atomicAdd(bins + ((src[t] >> 1) & 7), 1u);
    __syncthreads();
    if (t < 8) out[t] = bins[t];
}

extern "C" __global__ void tickets(const unsigned* src, unsigned* out) {
    __shared__ unsigned count[2];
    unsigned t = threadIdx.x;
    if (t < 2) count[t] = 0xfffffffdu;
    __syncthreads();
    unsigned bit = 0;
    if (src[t] & 1u) {
        // Use a runtime index. A compile-time constant address makes
        // NVRTC aggregate the increments with VOTEU and a single ADD.
        unsigned old = atomicAdd(&count[(src[t] >> 1) & 1], 1u);
        bit = 1u << ((old + 3u) & 31u);
    }
    // No dependence on which lane receives which ticket.
    unsigned issued = __reduce_or_sync(0xffffffff, bit);
    __syncthreads();
    out[2*t] = issued;
    out[2*t+1] = count[0];
}

extern "C" __global__ void local_index(const unsigned* src, unsigned* out) {
    volatile unsigned data[32];
    unsigned t = threadIdx.x, x = src[t];
    #pragma unroll 1
    for (unsigned i = 0; i < 32; ++i) data[i] = x ^ (i * 0x01010101u);
    out[t] = data[(x >> 12) & 31];
}
"""


def warp_results(words):
    halves = struct.unpack("<64H", struct.pack("<32I", *words))
    mask = sum((x & 1) << i for i, x in enumerate(words))
    for i, x in enumerate(words):
        y = words[31 - i]
        matches = sum(1 << j for j, w in enumerate(words) if (w & 7) == (x & 7))
        dot = i + sum((x >> b & 255) * (y >> b & 255) for b in range(0, 32, 8))
        row, col = divmod(i, 4)
        transposed = halves[16 * col + row] | halves[16 * col + row + 8] << 16
        same = int(matches == 0xffffffff)
        yield from (matches, same * 0xffffffff, same, mask, x.bit_count(), 32 - x.bit_length(),
                    int(f"{x:032b}"[::-1], 2), dot, transposed, words[i ^ 5])


def prepare(builder, tmp, args):
    code = compile_cuda(args.nvrtc, CUDA)

    def run(symbol, label, data, values):
        arena = Arena()
        src = arena.buffer(struct.pack(f"<{len(data)}I", *data)).offset
        expected = struct.pack(f"<{len(values)}I", *values)
        dst = arena.buffer(bytes([0xdd]) * len(expected), expected).offset
        launch = Launch(90, symbol, (1, 1, 1), (len(data), 1, 1), (1, 1, 1), 0,
                        struct.pack("<QQ", src, dst).hex(), arena.segments, len(arena.before))
        builder.add("operators/" + label, launch, code, arena.before, arena.expected,
                    ptrs=[0, 8], origin="Python")

    data = [(i * 0x9e3779b9) & 0xffffffff for i in range(128)]
    warp = data[:32]
    run("warp_ops", "match-groups", warp, list(warp_results(warp)))
    same = [x | 7 for x in warp]
    run("warp_ops", "match-all", same, list(warp_results(same)))
    bins = [x >> 9 & 31 for x in data]
    run("shared_bins", "shared-bins", bins, [i + bins.count(i) for i in range(32)])
    keys = [(x >> 1) & 7 for x in data if x & 1]
    run("masked_bins", "masked-bins", data, [(keys.count(i) - 3) & 0xffffffff for i in range(8)])
    selected = [x >> 17 & 1 for x in warp]
    count = sum(selected)
    run("tickets", "shared-tickets", selected, [(1 << count) - 1, count - 3] * 32)
    run("local_index", "local-index", warp, [x ^ ((x >> 12 & 31) * 0x01010101) for x in warp])

    for capture in ((ptx_fp64.arithmetic, 64, 64, 24, 8), (ptx_fp64.conversions, 32, 256, 8, 29)):
        ptx_fp64.prepare(90, args.ptxas, tmp, *capture)
        builder.saved("operators/fp64-" + capture[0].__name__, tmp, origin="H100+GB202")
