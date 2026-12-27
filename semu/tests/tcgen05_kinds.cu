// SM100 matrix type and sparse metadata probes. Inputs are laid out
// independently by tcgen05_cases.py. No device context or host launch
// is required to build this file.
#include <cstdint>

namespace {

__device__ __forceinline__ unsigned shared_address(const void* p) {
    return static_cast<unsigned>(__cvta_generic_to_shared(p));
}

__device__ __forceinline__ unsigned long long descriptor(const void* p, unsigned leading,
                                                          unsigned stride = 8) {
    return ((shared_address(p) & 0x3ffffu) >> 4) | (static_cast<unsigned long long>(leading) << 16)
         | (static_cast<unsigned long long>(stride) << 32) | (1ull << 46);
}

__device__ __forceinline__ void put_scales(unsigned addr, const unsigned* values) {
    // PTX requires each warp to populate its own 32-lane partition.
    const unsigned* src = values + 4 * (threadIdx.x & 31);
    asm volatile("tcgen05.st.sync.aligned.32x32b.x4.b32 [%0], {%1,%2,%3,%4};"
                 :: "r"(addr), "r"(src[0]), "r"(src[1]), "r"(src[2]), "r"(src[3]) : "memory");
}

enum class Kind { Half, TensorFloat, Byte, Integer, MxByte, MxFloat, NvFloat };

template <Kind K>
__device__ __forceinline__ unsigned long long operand(const void* p, unsigned rows,
                                                       unsigned multiplier, bool transpose) {
    if (!transpose) return descriptor(p, rows);
    if constexpr (K == Kind::TensorFloat) {
        // 32B atoms give a 512B tile. Adjacent MN tiles are contiguous,
        // and adjacent groups of four K rows are separated by all MN rows.
        return descriptor(p, 32, rows) | (1ull << 61);
    }
    constexpr unsigned k = K == Kind::Half ? 16 : 32;
    return descriptor(p, 8, k * multiplier);
}

template <Kind K, bool Sparse, bool Pair, unsigned Aux>
__device__ __forceinline__ void issue(unsigned base, unsigned long long a,
                                       unsigned long long b, unsigned idesc) {
    // Place metadata and scale vectors beyond D, including for wide tiles.
    #define OP(CODE, PRE, POST) \
        asm volatile("{ .reg .pred accum; setp.ne.u32 accum, 0, 0;" CODE \
                     " [%0], %1, %2, " PRE "%3, " POST "accum; }" \
                     :: "r"(base), "l"(a), "l"(b), "r"(idesc), "r"(base + Aux), \
                        "r"(base + Aux + 4), "r"(base + Aux + 8), "r"(0u) : "memory")
    #define MMA(NUM, CODE, POST) \
        if constexpr (Sparse) { \
            OP("tcgen05.mma.sp.cta_group::" #NUM ".kind::" CODE, "[%4], ", POST); \
        } else { \
            OP("tcgen05.mma.cta_group::" #NUM ".kind::" CODE, "", POST); \
        }
    #define UNSCALED(CODE) \
        if constexpr (Pair) { MMA(2, CODE, "{%7,%7,%7,%7,%7,%7,%7,%7}, "); } \
        else { MMA(1, CODE, "{%7,%7,%7,%7}, "); }
    #define BLOCK_SCALE(CODE) \
        if constexpr (Pair) { MMA(2, CODE, "[%5], [%6], "); } \
        else { MMA(1, CODE, "[%5], [%6], "); }
    if constexpr (K == Kind::Half) {
        UNSCALED("f16");
    } else if constexpr (K == Kind::TensorFloat) {
        UNSCALED("tf32");
    } else if constexpr (K == Kind::Byte) {
        UNSCALED("f8f6f4");
    } else if constexpr (K == Kind::Integer) {
        UNSCALED("i8");
    } else if constexpr (K == Kind::MxByte) {
        BLOCK_SCALE("mxf8f6f4.block_scale.scale_vec::1X");
    } else if constexpr (K == Kind::MxFloat) {
        BLOCK_SCALE("mxf4.block_scale.scale_vec::2X");
    } else {
        BLOCK_SCALE("mxf4nvf4.block_scale.scale_vec::4X");
    }
    #undef BLOCK_SCALE
    #undef UNSCALED
    #undef MMA
    #undef OP
}

__device__ __forceinline__ void rendezvous() {
    asm volatile("barrier.cluster.arrive.release; barrier.cluster.wait.acquire;" ::: "memory");
}

template <bool Pair = false, unsigned Columns = 128>
__device__ __forceinline__ unsigned allocate(unsigned* addr, unsigned long long* barrier) {
    if (threadIdx.x == 0)
        asm volatile("mbarrier.init.shared.b64 [%0], 1;"
                     :: "r"(shared_address(barrier)) : "memory");
    if (threadIdx.x < 32) {
        if constexpr (Pair)
            asm volatile("tcgen05.alloc.cta_group::2.sync.aligned.shared::cta.b32 [%0], %1;"
                         :: "r"(shared_address(addr)), "n"(Columns) : "memory");
        else
            asm volatile("tcgen05.alloc.cta_group::1.sync.aligned.shared::cta.b32 [%0], %1;"
                         :: "r"(shared_address(addr)), "n"(Columns) : "memory");
    }
    __syncthreads();
    return *addr;
}

template <bool Pair = false, unsigned Columns = 128>
__device__ __forceinline__ void release(unsigned base) {
    __syncthreads();
    if constexpr (Pair) rendezvous();
    if (threadIdx.x < 32) {
        if constexpr (Pair)
            asm volatile("tcgen05.dealloc.cta_group::2.sync.aligned.b32 %0, %1;"
                         "tcgen05.relinquish_alloc_permit.cta_group::2.sync.aligned;"
                         :: "r"(base), "n"(Columns) : "memory");
        else
            asm volatile("tcgen05.dealloc.cta_group::1.sync.aligned.b32 %0, %1;"
                         "tcgen05.relinquish_alloc_permit.cta_group::1.sync.aligned;"
                         :: "r"(base), "n"(Columns) : "memory");
    }
}

template <bool Pair = false>
__device__ __forceinline__ void commit(unsigned long long* barrier, unsigned phase = 0) {
    const auto bar = shared_address(barrier);
    if constexpr (Pair) {
        if (blockIdx.x == 0)
            asm volatile("tcgen05.commit.cta_group::2.mbarrier::arrive::one.multicast::cluster.b64 "
                         "[%0], %1;" :: "r"(bar), "h"(static_cast<unsigned short>(3)) : "memory");
    } else {
        asm volatile("tcgen05.commit.cta_group::1.mbarrier::arrive::one.b64 [%0];"
                     :: "r"(bar) : "memory");
    }
    asm volatile("{ .reg .pred done; L%=: mbarrier.try_wait.parity.shared.b64 done, [%0], %1;"
                 " @!done bra L%=; }" :: "r"(bar), "r"(phase) : "memory");
}

template <unsigned Words, bool Pack = false>
__device__ __forceinline__ void read_tile(unsigned* dst, unsigned base, bool write = true) {
    static_assert(Words % 8 == 0);
    __syncthreads();
    asm volatile("tcgen05.fence::after_thread_sync;" ::: "memory");
    #pragma unroll
    for (unsigned j = 0; j < Words; j += 8) {
        unsigned d[8];
        #define READ8(MODE) \
            asm volatile("tcgen05.ld.sync.aligned.32x32b.x8" MODE ".b32 " \
                         "{%0,%1,%2,%3,%4,%5,%6,%7}, [%8];" \
                         : "=r"(d[0]), "=r"(d[1]), "=r"(d[2]), "=r"(d[3]), \
                           "=r"(d[4]), "=r"(d[5]), "=r"(d[6]), "=r"(d[7]) \
                         : "r"(base + j * (Pack ? 2 : 1)) : "memory")
        if constexpr (Pack) { READ8(".pack::16b"); }
        else { READ8(""); }
        #undef READ8
        asm volatile("tcgen05.wait::ld.sync.aligned;" ::: "memory");
        if (write) {
            #pragma unroll
            for (int i = 0; i < 8; ++i) dst[threadIdx.x * Words + j + i] = d[i];
        }
    }
}

template <Kind K, bool Sparse, bool Pair, unsigned Rows, bool Pack, unsigned N>
__device__ __forceinline__ void tile(unsigned* dst, const unsigned* a, const unsigned* b,
                                      const unsigned* e, const unsigned* sa, const unsigned* sb,
                                      unsigned idesc) {
    // The ranks own different M rows of A and different N columns of B.
    constexpr unsigned cols = Pair ? N / 2 : N;
    constexpr unsigned aux = N == 64 ? 64 : 256;
    constexpr unsigned allocation = 2 * aux;
    constexpr unsigned words_a = Rows * 8;
    constexpr unsigned words_b = cols * (Sparse ? 16 : 8);
    // PTX layouts F and C use 16 of every 32 physical lanes. The
    // one-CTA M64 cases select the high half, and M128 pairs the low
    // half. Dense M128 pairs split N across two full 64-row tiles.
    constexpr bool partial = Rows == 64 && (!Pair || Sparse);
    constexpr bool upper = partial && !Pair;
    constexpr unsigned columns = Rows == 64 && !partial ? N / 2 : N;
    constexpr unsigned words_d = Pack ? columns / 2 : columns;
    __shared__ __align__(512) unsigned lhs[words_a];
    __shared__ __align__(512) unsigned rhs[words_b];
    __shared__ unsigned long long barrier;
    __shared__ unsigned addr;
    const auto tid = threadIdx.x;
    const auto rank = Pair ? blockIdx.x : 0u;
    for (unsigned j = tid; j < words_a; j += 128) lhs[j] = a[rank * words_a + j];
    for (unsigned j = tid; j < words_b; j += 128) rhs[j] = b[rank * words_b + j];
    const auto base = allocate<Pair, allocation>(&addr, &barrier);
    if constexpr (Sparse) {
        const auto i = (rank * 128 + tid) * 2;
        asm volatile("tcgen05.st.sync.aligned.32x32b.x2.b32 [%0], {%1,%2};"
                     :: "r"(base + aux), "r"(e[i]), "r"(e[i + 1]) : "memory");
    }
    if constexpr (K == Kind::MxByte || K == Kind::MxFloat || K == Kind::NvFloat) {
        // A pair supplies one 32x4 block per physical D partition. An
        // M128 pair stores opposite N halves in warps 0-1 and 2-3.
        const auto block = Pair ? (rank * 4 + tid / 32) * 128 : 0u;
        put_scales(base + aux + 4, sa + block);
        if constexpr (N == 64) {
            put_scales(base + aux + 8, sb + block);
        } else {
            // Reserve the same two 128-column blocks for all wide controls.
            put_scales(base + aux + 8, sb + block + rank * 512);
            put_scales(base + aux + 12, sb + block + rank * 512 + 512);
        }
    }
    asm volatile("tcgen05.wait::st.sync.aligned; fence.proxy.async.shared::cta;" ::: "memory");
    __syncthreads();
    if constexpr (Pair) rendezvous();
    if (tid == 0) {
        if (rank == 0) {
            const auto a_desc = operand<K>(lhs, Rows, 1, idesc & (1u << 15));
            const auto b_desc = operand<K>(rhs, cols, 1 + Sparse, idesc & (1u << 16));
            // D and E must have the same origin. STTM and LDTM,
            // both 32x32b, access the full warp at origin zero.
            issue<K, Sparse, Pair, aux>(base + (upper ? 16u << 16 : 0u), a_desc, b_desc, idesc);
        }
        commit<Pair>(&barrier);
    }
    const bool write = !partial || ((tid & 16) != 0) == upper;
    read_tile<words_d, Pack>(dst + rank * 128 * words_d, base, write);
    release<Pair, allocation>(base);
}

// Sparse weight-stationary MMA. A, E and D use distinct TMEM columns
// so that all six M/N shapes share one allocation and one input ABI.
template <Kind K, bool Tmem, bool Pack>
__device__ __forceinline__ void ws_sparse_tile(unsigned* dst, const unsigned* a,
                                               const unsigned* b, const unsigned* e,
                                               unsigned idesc) {
    __shared__ __align__(128) unsigned lhs[Tmem ? 1 : 128 * 8];
    __shared__ __align__(128) unsigned rhs[128 * 16];
    __shared__ unsigned addr;
    __shared__ unsigned long long barrier;
    const auto tid = threadIdx.x;
    const auto m = (idesc >> 24 & 31) * 16;
    const auto n = (idesc >> 17 & 63) * 8;
    if constexpr (!Tmem) {
        for (unsigned i = tid; i < m * 8; i += 128) lhs[i] = a[i];
    }
    for (unsigned i = tid; i < n * 16; i += 128) rhs[i] = b[i];
    const auto base = allocate<false, 256>(&addr, &barrier);
    asm volatile("tcgen05.st.sync.aligned.32x32b.x2.b32 [%0], {%1,%2};"
                 :: "r"(base + 128), "r"(e[tid * 2]), "r"(e[tid * 2 + 1]) : "memory");
    if constexpr (Tmem) {
        const auto* r = a + tid * 8;
        asm volatile("tcgen05.st.sync.aligned.32x32b.x8.b32 [%0], {%1,%2,%3,%4,%5,%6,%7,%8};"
                     :: "r"(base + 136), "r"(r[0]), "r"(r[1]), "r"(r[2]), "r"(r[3]),
                        "r"(r[4]), "r"(r[5]), "r"(r[6]), "r"(r[7]) : "memory");
    }
    asm volatile("tcgen05.wait::st.sync.aligned; fence.proxy.async.shared::cta;" ::: "memory");
    __syncthreads();
    if (tid == 0) {
        // Four sub-masks use two columns then skip two, with different
        // initial positions. Only the low 128/M sub-masks participate.
        constexpr auto mask = (1ull << 48) | (1ull << 40) | (1ull << 39) |
                              (6ull << 32) | 0x01000100ull;
        // Subtract the second dot for FP16 output. Exact input
        // products make any first-instruction rounding error visible.
        const unsigned second = Pack ? idesc ^ (1u << 13) : idesc;
        #define WS_SP(CODE, A, OPERAND) \
            asm volatile("{ .reg .pred p; setp.ne.u32 p, 0, 0;" \
                         "tcgen05.mma.ws.sp.cta_group::1.kind::" CODE ".collector::b2::fill " \
                         "[%0], " A ", %2, [%3], %4, p;" \
                         "tcgen05.mma.ws.sp.cta_group::1.kind::" CODE ".collector::b2::lastuse " \
                         "[%0], " A ", %2, [%3], %6, !p, %5; }" \
                         :: "r"(base), OPERAND, "l"(descriptor(rhs, n)), "r"(base + 128), \
                            "r"(idesc), "l"(mask), "r"(second) : "memory")
        #define ISSUE(CODE) \
            if constexpr (Tmem) { WS_SP(CODE, "[%1]", "r"(base + 136)); } \
            else { WS_SP(CODE, "%1", "l"(descriptor(lhs, m))); }
        if constexpr (K == Kind::Half) { ISSUE("f16"); }
        else if constexpr (K == Kind::TensorFloat) { ISSUE("tf32"); }
        else if constexpr (K == Kind::Integer) { ISSUE("i8"); }
        else { ISSUE("f8f6f4"); }
        #undef ISSUE
        #undef WS_SP
        commit(&barrier);
    }
    // Each group of eight register words holds eight F32/I32 or
    // sixteen F16 elements. Pack leaves the unused high halves in TMEM.
    constexpr auto elements = Pack ? 16 : 8;
    for (unsigned j = 0; j < m * n / 128; j += elements)
        read_tile<8, Pack>(dst + (Pack ? 64 : 128) * j, base + j);
    release<false, 256>(base);
}
}  // namespace

#define WS_KERNEL(NAME, TYPE, TMEM, PACK) \
    extern "C" __global__ void NAME(unsigned* dst, const unsigned* a, const unsigned* b, \
                                    const unsigned* e, unsigned idesc) { \
        ws_sparse_tile<Kind::TYPE, TMEM, PACK>(dst, a, b, e, idesc); \
    }
#define WS_KERNELS(NAME, TYPE, PACK) \
    WS_KERNEL(NAME##_ws_sp_ss, TYPE, false, PACK) \
    WS_KERNEL(NAME##_ws_sp_ts, TYPE, true, PACK)
WS_KERNELS(half, Half, false)
WS_KERNELS(tf32, TensorFloat, false)
WS_KERNELS(fp8, Byte, false)
WS_KERNELS(int8, Integer, false)
WS_KERNELS(half_d16, Half, true)
WS_KERNELS(fp8_d16, Byte, true)
#undef WS_KERNELS
#undef WS_KERNEL

#define TILE_KERNEL(NAME, TYPE, SP, PAIR, ROWS, PACK, N, ATTR) \
    extern "C" __global__ void ATTR NAME(unsigned* dst, const unsigned* a, const unsigned* b, \
        const unsigned* e, const unsigned* sa, const unsigned* sb, unsigned idesc) { \
        tile<Kind::TYPE, SP, PAIR, ROWS, PACK, N>(dst, a, b, e, sa, sb, idesc); \
    }
#define KERNEL(NAME, TYPE, SP, PAIR, ROWS, PACK, ATTR) \
    TILE_KERNEL(NAME, TYPE, SP, PAIR, ROWS, PACK, 64, ATTR)
#define PAIR(NAME, TYPE, SP, ROWS, PACK) \
    KERNEL(NAME, TYPE, SP, true, ROWS, PACK, __cluster_dims__(2, 1, 1))
#define TESTS(NAME, TYPE, PACK) \
    KERNEL(NAME, TYPE, false, false, 128, PACK, ) \
    KERNEL(NAME##_sp, TYPE, true, false, 128, PACK, ) \
    PAIR(NAME##_pair256, TYPE, false, 128, PACK) \
    PAIR(NAME##_sp_pair256, TYPE, true, 128, PACK) \
    PAIR(NAME##_pair128, TYPE, false, 64, PACK)
#define UNSCALED(NAME, TYPE, PACK) \
    TESTS(NAME, TYPE, PACK) \
    KERNEL(NAME##_m64, TYPE, false, false, 64, PACK, ) \
    KERNEL(NAME##_sp_m64, TYPE, true, false, 64, PACK, ) \
    PAIR(NAME##_sp_pair128, TYPE, true, 64, PACK)
UNSCALED(half_tile, Half, false)
UNSCALED(tf32_tile, TensorFloat, false)
UNSCALED(fp8_tile, Byte, false)
UNSCALED(int8_tile, Integer, false)
UNSCALED(half_d16_tile, Half, true)
UNSCALED(fp8_d16_tile, Byte, true)
TESTS(mx8_tile, MxByte, false)
TESTS(mx4_tile, MxFloat, false)
TESTS(nv4_tile, NvFloat, false)
#define WIDE(N) \
    TILE_KERNEL(mx8_tile_pair128_n##N, MxByte, false, true, 64, false, N, __cluster_dims__(2, 1, 1)) \
    TILE_KERNEL(mx8_tile_pair256_n##N, MxByte, false, true, 128, false, N, __cluster_dims__(2, 1, 1)) \
    TILE_KERNEL(mx8_tile_sp_pair256_n##N, MxByte, true, true, 128, false, N, __cluster_dims__(2, 1, 1))
WIDE(96)
WIDE(128)
WIDE(256)
#undef WIDE
#undef TILE_KERNEL
#undef UNSCALED
#undef TESTS
#undef PAIR
#undef KERNEL

// Apply every legal shape to raw, padded FP6 and padded FP4
// interpretations of the same SMEM rows. The 4x256b copies replace
// the final row in each partition after shifting the wide tiles.
template <bool Pair>
__device__ __forceinline__ void copy_shapes(unsigned* dst, const unsigned* src) {
    __shared__ __align__(128) unsigned block[1024];
    __shared__ unsigned long long barrier;
    __shared__ unsigned addr;
    const auto rank = Pair ? blockIdx.x : 0u;
    for (unsigned i = threadIdx.x; i < 1024; i += 128) block[i] = src[1024 * rank + i];
    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");
    const auto base = allocate<Pair>(&addr, &barrier);
    if constexpr (Pair) rendezvous();
    const auto desc = descriptor(block, 128);
    constexpr unsigned group = Pair ? 2 : 1;
    #define COPY(OFFSET, SHAPE) \
        asm volatile("tcgen05.cp.cta_group::%2." SHAPE " [%0], %1;" \
                     :: "r"(base + (OFFSET)), "l"(desc), "n"(group) : "memory")
    #define TILE(OFFSET, FMT) \
        COPY(OFFSET, "128x128b" FMT); \
        COPY(OFFSET + 4, "64x128b.warpx2::02_13" FMT); \
        COPY(OFFSET + 8, "64x128b.warpx2::01_23" FMT); \
        COPY(OFFSET + 12, "32x128b.warpx4" FMT); \
        COPY(OFFSET + 16, "128x256b" FMT)
    if (threadIdx.x == 0) {
        if (rank == 0) {
            TILE(0, "");
            TILE(24, ".b8x16.b6x16_p32");
            TILE(48, ".b8x16.b4x16_p64");
        }
        commit<Pair>(&barrier);
    }
    #undef TILE
    // Do not reuse the barrier until both CTAs have seen phase zero.
    if constexpr (Pair) {
        __syncthreads();
        rendezvous();
    }
    if (threadIdx.x == 0) {
        if (rank == 0) {
            asm volatile("tcgen05.fence::after_thread_sync;" ::: "memory");
            // The same-warp shift -> 4x256b edge is one of the
            // ordered pairs in PTX ISA §9.7.18.6.2.
            #define REFILL(OFFSET, FMT) \
                asm volatile("tcgen05.shift.cta_group::%1.down [%0];" \
                             :: "r"(base + OFFSET), "n"(group) : "memory"); \
                COPY((31u << 16) + OFFSET, "4x256b" FMT)
            REFILL(16, "");
            REFILL(40, ".b8x16.b6x16_p32");
            REFILL(64, ".b8x16.b4x16_p64");
            #undef REFILL
        }
        commit<Pair>(&barrier, 1);
    }
    #undef COPY
    read_tile<72>(dst + rank * 128 * 72, base);
    release<Pair>(base);
}

extern "C" __global__ void copy_views(unsigned* dst, const unsigned* src) {
    copy_shapes<false>(dst, src);
}
extern "C" __global__ void __cluster_dims__(2, 1, 1)
copy_views_pair(unsigned* dst, const unsigned* src) {
    copy_shapes<true>(dst, src);
}

// Half accumulators occupy one TMEM word per element. The input and
// output arrays each pack 16 binary16 elements into eight 32-bit words.
extern "C" __global__ void half_accumulate(unsigned* dst, const unsigned* a,
                                            const unsigned* b, const unsigned* c,
                                            const unsigned* mask, unsigned idesc) {
    __shared__ __align__(128) unsigned rhs[128];
    __shared__ unsigned long long barrier;
    __shared__ unsigned addr;
    const auto tid = threadIdx.x;
    rhs[tid] = b[tid];
    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");
    const auto base = allocate(&addr, &barrier);
    a += 8 * tid;
    c += 8 * tid;
    asm volatile("tcgen05.st.sync.aligned.32x32b.x8.unpack::16b.b32 "
                 "[%0], {%1,%2,%3,%4,%5,%6,%7,%8};"
                 :: "r"(base), "r"(c[0]), "r"(c[1]), "r"(c[2]), "r"(c[3]),
                    "r"(c[4]), "r"(c[5]), "r"(c[6]), "r"(c[7]) : "memory");
    asm volatile("tcgen05.st.sync.aligned.32x32b.x8.b32 "
                 "[%0], {%1,%2,%3,%4,%5,%6,%7,%8};"
                 :: "r"(base + 16), "r"(a[0]), "r"(a[1]), "r"(a[2]), "r"(a[3]),
                    "r"(a[4]), "r"(a[5]), "r"(a[6]), "r"(a[7]) : "memory");
    asm volatile("tcgen05.wait::st.sync.aligned;" ::: "memory");
    __syncthreads();
    if (tid == 0) {
        asm volatile("{ .reg .pred accum; setp.ne.u32 accum, 1, 0;"
                     "tcgen05.mma.cta_group::1.kind::f16 [%0], [%1], %2, %3, "
                     "{%4,%5,%6,%7}, accum, 3; }"
                     :: "r"(base), "r"(base + 16), "l"(descriptor(rhs, 16)), "r"(idesc),
                        "r"(mask[0]), "r"(mask[1]), "r"(mask[2]), "r"(mask[3]) : "memory");
        commit(&barrier);
    }
    read_tile<8, true>(dst, base);
    release(base);
}
