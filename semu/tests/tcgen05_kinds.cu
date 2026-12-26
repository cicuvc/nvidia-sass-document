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
    const unsigned* src = values + 4 * threadIdx.x;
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

template <Kind K, bool Sparse>
__device__ __forceinline__ void issue(unsigned base, unsigned long long a,
                                       unsigned long long b, unsigned idesc) {
    // Every variant has the same input list. The sparse forms use two
    // extra TMEM metadata columns at 64. Scales start at 68 and 72.
    #define OP(CODE, PRE, POST) \
        asm volatile("{ .reg .pred accum; setp.ne.u32 accum, 0, 0;" CODE \
                     " [%0], %1, %2, " PRE "%3, " POST "accum; }" \
                     :: "r"(base), "l"(a), "l"(b), "r"(idesc), "r"(base + 64), \
                        "r"(base + 68), "r"(base + 72), "r"(0u) : "memory")
    #define MMA(CODE, POST) \
        if constexpr (Sparse) { \
            OP("tcgen05.mma.sp.cta_group::1.kind::" CODE, "[%4], ", POST); \
        } else { \
            OP("tcgen05.mma.cta_group::1.kind::" CODE, "", POST); \
        }
    if constexpr (K == Kind::Half) {
        MMA("f16", "{%7,%7,%7,%7}, ");
    } else if constexpr (K == Kind::TensorFloat) {
        MMA("tf32", "{%7,%7,%7,%7}, ");
    } else if constexpr (K == Kind::Byte) {
        MMA("f8f6f4", "{%7,%7,%7,%7}, ");
    } else if constexpr (K == Kind::Integer) {
        MMA("i8", "{%7,%7,%7,%7}, ");
    } else if constexpr (K == Kind::MxByte) {
        MMA("mxf8f6f4.block_scale.scale_vec::1X", "[%5], [%6], ");
    } else if constexpr (K == Kind::MxFloat) {
        MMA("mxf4.block_scale.scale_vec::2X", "[%5], [%6], ");
    } else {
        MMA("mxf4nvf4.block_scale.scale_vec::4X", "[%5], [%6], ");
    }
    #undef MMA
    #undef OP
}

__device__ __forceinline__ unsigned allocate(unsigned* addr, unsigned long long* barrier) {
    if (threadIdx.x == 0)
        asm volatile("mbarrier.init.shared.b64 [%0], 1;"
                     :: "r"(shared_address(barrier)) : "memory");
    if (threadIdx.x < 32)
        asm volatile("tcgen05.alloc.cta_group::1.sync.aligned.shared::cta.b32 [%0], 128;"
                     :: "r"(shared_address(addr)) : "memory");
    __syncthreads();
    return *addr;
}

__device__ __forceinline__ void release(unsigned base) {
    __syncthreads();
    if (threadIdx.x < 32) {
        asm volatile("tcgen05.dealloc.cta_group::1.sync.aligned.b32 %0, 128;"
                     "tcgen05.relinquish_alloc_permit.cta_group::1.sync.aligned;"
                     :: "r"(base) : "memory");
    }
}

__device__ __forceinline__ void commit(unsigned long long* barrier, unsigned phase = 0) {
    asm volatile("tcgen05.commit.cta_group::1.mbarrier::arrive::one.b64 [%0];"
                 "{ .reg .pred done; L%=: mbarrier.try_wait.parity.shared.b64 done, [%0], %1;"
                 " @!done bra L%=; }" :: "r"(shared_address(barrier)), "r"(phase) : "memory");
}

template <unsigned Words, bool Pack = false>
__device__ __forceinline__ void read_tile(unsigned* dst, unsigned base) {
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
        #pragma unroll
        for (int i = 0; i < 8; ++i) dst[threadIdx.x * Words + j + i] = d[i];
    }
}

template <Kind K, bool Sparse>
__device__ __forceinline__ void tile(unsigned* dst, const unsigned* a, const unsigned* b,
                                      const unsigned* e, const unsigned* sa, const unsigned* sb,
                                      unsigned idesc) {
    __shared__ __align__(512) unsigned lhs[1024];
    __shared__ __align__(512) unsigned rhs[Sparse ? 1024 : 512];
    __shared__ unsigned long long barrier;
    __shared__ unsigned addr;
    const auto tid = threadIdx.x;
    for (unsigned j = tid; j < 1024; j += 128) lhs[j] = a[j];
    for (unsigned j = tid; j < (Sparse ? 1024 : 512); j += 128) rhs[j] = b[j];
    const auto base = allocate(&addr, &barrier);
    if constexpr (Sparse) {
        asm volatile("tcgen05.st.sync.aligned.32x32b.x2.b32 [%0], {%1,%2};"
                     :: "r"(base + 64), "r"(e[2 * tid]), "r"(e[2 * tid + 1]) : "memory");
    }
    if constexpr (K == Kind::MxByte || K == Kind::MxFloat || K == Kind::NvFloat) {
        if (tid < 32) {
            put_scales(base + 68, sa);
            put_scales(base + 72, sb);
        }
    }
    asm volatile("tcgen05.wait::st.sync.aligned; fence.proxy.async.shared::cta;" ::: "memory");
    __syncthreads();
    if (tid == 0) {
        const auto a_desc = operand<K>(lhs, 128, 1, idesc & (1u << 15));
        const auto b_desc = operand<K>(rhs, 64, 1 + Sparse, idesc & (1u << 16));
        issue<K, Sparse>(base, a_desc, b_desc, idesc);
        commit(&barrier);
    }
    read_tile<64>(dst, base);
    release(base);
}

}  // namespace

#define KERNEL(NAME, TYPE, SP) \
    extern "C" __global__ void NAME(unsigned* dst, const unsigned* a, const unsigned* b, \
        const unsigned* e, const unsigned* sa, const unsigned* sb, unsigned idesc) { \
        tile<Kind::TYPE, SP>(dst, a, b, e, sa, sb, idesc); \
    }
#define TESTS(NAME, TYPE) KERNEL(NAME, TYPE, false) KERNEL(NAME##_sp, TYPE, true)
TESTS(half_tile, Half)
TESTS(tf32_tile, TensorFloat)
TESTS(fp8_tile, Byte)
TESTS(int8_tile, Integer)
TESTS(mx8_tile, MxByte)
TESTS(mx4_tile, MxFloat)
TESTS(nv4_tile, NvFloat)

// Pair 32-bit and decompressed views of the same 128 consecutive SMEM
// rows. The final copy refreshes lane 31 in each partition after shift.
extern "C" __global__ void copy_views(unsigned* dst, const unsigned* src) {
    __shared__ __align__(128) unsigned block[1024];
    __shared__ unsigned long long barrier;
    __shared__ unsigned addr;
    for (unsigned i = threadIdx.x; i < 1024; i += 128) block[i] = src[i];
    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");
    const auto base = allocate(&addr, &barrier);
    if (threadIdx.x == 0) {
        const auto desc = descriptor(block, 128);
        #define COPY(OFFSET, SHAPE) \
            asm volatile("tcgen05.cp.cta_group::1." SHAPE " [%0], %1;" \
                         :: "r"(base + (OFFSET)), "l"(desc) : "memory")
        COPY(0, "128x128b");
        COPY(4, "64x128b.warpx2::02_13");
        COPY(8, "64x128b.warpx2::01_23");
        COPY(12, "32x128b.warpx4");
        COPY(16, "128x128b.b8x16.b6x16_p32");
        COPY(20, "128x128b.b8x16.b4x16_p64");
        COPY(24, "128x256b");
        // cp -> shift requires completion. The same-warp shift -> 4x256b
        // edge below is one of the ordered pairs in PTX ISA §9.7.18.6.2.
        commit(&barrier);
        asm volatile("tcgen05.fence::after_thread_sync;" ::: "memory");
        asm volatile("tcgen05.shift.cta_group::1.down [%0];" :: "r"(base + 24) : "memory");
        COPY((31u << 16) + 24, "4x256b");
        #undef COPY
        commit(&barrier, 1);
    }
    read_tile<32>(dst, base);
    release(base);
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
