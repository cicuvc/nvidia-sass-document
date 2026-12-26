// SM100 matrix type and sparse metadata probes. Inputs are laid out
// independently by tcgen05_cases.py. No device context or host launch
// is required to build this file.
#include <cstdint>

namespace {

__device__ __forceinline__ unsigned shared_address(const void* p) {
    return static_cast<unsigned>(__cvta_generic_to_shared(p));
}

__device__ __forceinline__ unsigned long long descriptor(const void* p, unsigned rows) {
    return ((shared_address(p) & 0x3ffffu) >> 4) | (static_cast<unsigned long long>(rows) << 16)
         | (8ull << 32) | (1ull << 46);
}

__device__ __forceinline__ void put_scales(unsigned addr, const unsigned* values) {
    const unsigned* src = values + 4 * threadIdx.x;
    asm volatile("tcgen05.st.sync.aligned.32x32b.x4.b32 [%0], {%1,%2,%3,%4};"
                 :: "r"(addr), "r"(src[0]), "r"(src[1]), "r"(src[2]), "r"(src[3]) : "memory");
}

enum class Kind { Half, TensorFloat, Byte, Integer, MxByte, MxFloat, NvFloat };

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

template <Kind K, bool Sparse>
__device__ __forceinline__ void tile(unsigned* dst, const unsigned* a, const unsigned* b,
                                      const unsigned* e, const unsigned* sa, const unsigned* sb,
                                      unsigned idesc) {
    __shared__ __align__(128) unsigned lhs[1024];
    __shared__ __align__(128) unsigned rhs[Sparse ? 1024 : 512];
    __shared__ unsigned long long barrier;
    __shared__ unsigned addr;
    const auto tid = threadIdx.x;
    for (unsigned j = tid; j < 1024; j += 128) lhs[j] = a[j];
    for (unsigned j = tid; j < (Sparse ? 1024 : 512); j += 128) rhs[j] = b[j];
    if (tid == 0)
        asm volatile("mbarrier.init.shared.b64 [%0], 1;" :: "r"(shared_address(&barrier)) : "memory");
    if (tid < 32)
        asm volatile("tcgen05.alloc.cta_group::1.sync.aligned.shared::cta.b32 [%0], 128;"
                     :: "r"(shared_address(&addr)) : "memory");
    __syncthreads();
    const auto base = addr;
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
        issue<K, Sparse>(base, descriptor(lhs, 128), descriptor(rhs, 64), idesc);
        const auto bar = shared_address(&barrier);
        asm volatile("tcgen05.commit.cta_group::1.mbarrier::arrive::one.b64 [%0];"
                     "{ .reg .pred done; L%=: mbarrier.try_wait.parity.shared.b64 done, [%0], 0;"
                     " @!done bra L%=; }" :: "r"(bar) : "memory");
    }
    __syncthreads();
    asm volatile("tcgen05.fence::after_thread_sync;" ::: "memory");
    #pragma unroll
    for (unsigned j = 0; j < 64; j += 8) {
        unsigned d[8];
        asm volatile("tcgen05.ld.sync.aligned.32x32b.x8.b32 "
                     "{%0,%1,%2,%3,%4,%5,%6,%7}, [%8];"
                     : "=r"(d[0]), "=r"(d[1]), "=r"(d[2]), "=r"(d[3]),
                       "=r"(d[4]), "=r"(d[5]), "=r"(d[6]), "=r"(d[7])
                     : "r"(base + j) : "memory");
        asm volatile("tcgen05.wait::ld.sync.aligned;" ::: "memory");
        #pragma unroll
        for (int i = 0; i < 8; ++i) dst[tid * 64 + j + i] = d[i];
    }
    __syncthreads();
    if (tid < 32) {
        asm volatile("tcgen05.dealloc.cta_group::1.sync.aligned.b32 %0, 128;"
                     "tcgen05.relinquish_alloc_permit.cta_group::1.sync.aligned;"
                     :: "r"(base) : "memory");
    }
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
