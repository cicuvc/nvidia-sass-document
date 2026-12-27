// CPU replay targets compiled by nvcc_matrix.py. Each CTA owns a
// disjoint output slice, including allocation addresses and untouched
// columns, so the host reference can distinguish peer routing errors.
#include <cstdint>

namespace {

__device__ __forceinline__ unsigned shared_address(const void* p) {
    return static_cast<unsigned>(__cvta_generic_to_shared(p));
}

__device__ __forceinline__ void rendezvous() {
    asm volatile("barrier.cluster.arrive.release; barrier.cluster.wait.acquire;" ::: "memory");
}

__device__ __forceinline__ void allocate(unsigned* location) {
    asm volatile("tcgen05.alloc.cta_group::2.sync.aligned.shared::cta.b32 [%0], 32;"
                 :: "r"(shared_address(location)) : "memory");
}

__device__ __forceinline__ void release(unsigned addr) {
    asm volatile("tcgen05.dealloc.cta_group::2.sync.aligned.b32 %0, 32;"
                 :: "r"(addr) : "memory");
}

__device__ __forceinline__ void relinquish() {
    asm volatile("tcgen05.relinquish_alloc_permit.cta_group::2.sync.aligned;" ::: "memory");
}

__device__ __forceinline__ unsigned long long descriptor(const void* p, unsigned rows) {
    return ((shared_address(p) & 0x3ffffu) >> 4) | (static_cast<unsigned long long>(rows) << 16)
         | (8ull << 32) | (1ull << 46);
}

__device__ __forceinline__ void finish(unsigned bar) {
    if (blockIdx.x == 0) {
        asm volatile("tcgen05.commit.cta_group::2.mbarrier::arrive::one.multicast::cluster.b64 "
                     "[%0], %1;" :: "r"(bar), "h"(static_cast<unsigned short>(3)) : "memory");
    }
    asm volatile("{ .reg .pred done; L%=: "
                 "mbarrier.try_wait.parity.shared.b64 done, [%0], 0; @!done bra L%=; }"
                 :: "r"(bar) : "memory");
}

__device__ __forceinline__ void save8(unsigned* out, unsigned addr) {
    unsigned d[8];
    asm volatile("tcgen05.ld.sync.aligned.32x32b.x8.b32 "
                 "{%0,%1,%2,%3,%4,%5,%6,%7}, [%8];"
                 : "=r"(d[0]), "=r"(d[1]), "=r"(d[2]), "=r"(d[3]),
                   "=r"(d[4]), "=r"(d[5]), "=r"(d[6]), "=r"(d[7])
                 : "r"(addr) : "memory");
    asm volatile("tcgen05.wait::ld.sync.aligned;" ::: "memory");
    #pragma unroll
    for (int i = 0; i < 8; ++i) out[i] = d[i];
}

}  // namespace

extern "C" __global__ void __cluster_dims__(2, 1, 1)
pair_allocate(unsigned* out) {
    __shared__ unsigned slots[2];
    allocate(&slots[0]);
    allocate(&slots[1]);
    __syncwarp();
    unsigned offset = (blockIdx.x * 32 + threadIdx.x) * 2;
    out[offset] = slots[0];
    out[offset + 1] = slots[1];
    release(slots[1]);
    release(slots[0]);
    relinquish();
}

template <bool Multiply>
__device__ void pair_tile(unsigned* out) {
    __shared__ __align__(128) unsigned a[1024];
    __shared__ __align__(128) unsigned b[64];
    __shared__ unsigned long long bar;
    __shared__ unsigned addr;
    const auto t = threadIdx.x;
    const auto rank = blockIdx.x;
    for (unsigned j = t; j < 1024; j += 128) {
        if (Multiply) a[j] = rank ? 0x40004000 : 0x3c003c00;
        else a[j] = 0x51000000u | (rank << 16) | j;
    }
    if (Multiply && t < 64) b[t] = rank ? 0x44004400 : 0x42004200;
    if (t == 0)
        asm volatile("mbarrier.init.shared.b64 [%0], 1;"
                     :: "r"(shared_address(&bar)) : "memory");
    if (t < 32) allocate(&addr);
    __syncthreads();
    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");
#ifdef SEMU_RELAXED_PEER_INPUTS
    // Deliberately racy CPU-only control for matrix_peer_order.py.
    asm volatile("barrier.cluster.arrive.relaxed; barrier.cluster.wait.acquire;" ::: "memory");
#else
    rendezvous();
#endif
    if (t == 0) {
        if (rank == 0) {
            if (Multiply) {
                // m256n16k16, FP16 inputs, FP32 output and zero initial D.
                asm volatile("{ .reg .pred enable; setp.ne.u32 enable, 0, 0;"
                             "tcgen05.mma.cta_group::2.kind::f16 [%0], %1, %2, %3, "
                             "{%4,%4,%4,%4,%4,%4,%4,%4}, enable; }"
                             :: "r"(addr), "l"(descriptor(a, 128)), "l"(descriptor(b, 8)),
                                "r"(0x10040010u), "r"(0u) : "memory");
            } else {
                asm volatile("tcgen05.cp.cta_group::2.128x256b [%0], %1;"
                             :: "r"(addr), "l"(descriptor(a, 128)) : "memory");
            }
        }
        finish(shared_address(&bar));
    }
    __syncthreads();
    asm volatile("tcgen05.fence::after_thread_sync;" ::: "memory");
    unsigned offset = (rank * 128 + t) * (Multiply ? 16 : 8);
    save8(out + offset, addr);
    if (Multiply) save8(out + offset + 8, addr + 8);
    rendezvous();
    if (t < 32) {
        release(addr);
        relinquish();
    }
}

extern "C" __global__ void __cluster_dims__(2, 1, 1)
pair_copy(unsigned* out) { pair_tile<false>(out); }

extern "C" __global__ void __cluster_dims__(2, 1, 1)
pair_mma(unsigned* out) { pair_tile<true>(out); }
