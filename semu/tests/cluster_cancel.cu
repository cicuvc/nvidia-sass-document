#include <cuda_runtime.h>
extern "C" __global__ void steal(unsigned* out) {
    __shared__ alignas(16) uint4 response;
    __shared__ unsigned long long bar;
    unsigned b = __cvta_generic_to_shared(&bar);
    unsigned p = __cvta_generic_to_shared(&response);
    unsigned rank;
    asm volatile("mov.u32 %0, %%cluster_ctarank;" : "=r"(rank));
    asm volatile("mbarrier.init.shared::cta.b64 [%0], 1;"
                 "fence.mbarrier_init.release.cluster;"
                 "mbarrier.arrive.expect_tx.shared::cta.b64 _, [%0], 16;"
                 "barrier.cluster.arrive; barrier.cluster.wait;" :: "r"(b) : "memory");
    if (rank == 0) {
        asm volatile("clusterlaunchcontrol.try_cancel.async.shared::cta."
                     "mbarrier::complete_tx::bytes.multicast::cluster::all.b128 [%0], [%1];"
                     :: "r"(p), "r"(b) : "memory");
    }
    unsigned ready;
    do {
        asm volatile("{ .reg .pred r; mbarrier.try_wait.parity.shared::cta.b64 r, [%1], 0;"
                     "selp.u32 %0, 1, 0, r; }" : "=r"(ready) : "r"(b) : "memory");
    } while (!ready);
    unsigned x = 0, y = 0, z = 0, valid;
    asm volatile("{ .reg .pred c; .reg .b128 h; ld.shared.b128 h, [%4];"
                 "clusterlaunchcontrol.query_cancel.is_canceled.pred.b128 c, h;"
                 "selp.u32 %3, 1, 0, c;"
                 "@c clusterlaunchcontrol.query_cancel.get_first_ctaid.v4.b32.b128 {%0, %1, %2, _}, h; }"
                 : "+r"(x), "+r"(y), "+r"(z), "=r"(valid) : "r"(p) : "memory");
    unsigned i = blockIdx.x + gridDim.x * (blockIdx.y + gridDim.y * blockIdx.z);
    out[i] = valid ? x + gridDim.x * (y + gridDim.y * z) + 1 : 0;
    asm volatile("barrier.cluster.arrive; barrier.cluster.wait;" ::: "memory");
}
