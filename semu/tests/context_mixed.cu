// Compile separately for SM90, SM100 and SM120. This fixture is never launched on a GPU.
struct Frame {
    unsigned *output;
    unsigned table[32];
};

extern "C" __global__ void __cluster_dims__(2, 1, 1)
update(const __grid_constant__ Frame frame, unsigned *count, float *fp) {
    extern __shared__ unsigned shared[];
    const unsigned t = threadIdx.x;
    unsigned entry;
    asm volatile("ld.global.u32 %0, [%1];"
                 : "=r"(entry) : "l"(&frame.table[t]) : "memory");
    shared[t] = entry + blockIdx.x;
    asm volatile("barrier.cluster.arrive; barrier.cluster.wait;" ::: "memory");
    const unsigned off = __cvta_generic_to_shared(&shared[31 - t]);
    unsigned mapped, peer;
    asm volatile("mapa.shared::cluster.u32 %0, %1, %2;"
                 : "=r"(mapped) : "r"(off), "r"((blockIdx.x & 1) ^ 1));
    asm volatile("ld.shared::cluster.u32 %0, [%1];"
                 : "=r"(peer) : "r"(mapped) : "memory");
    frame.output[blockIdx.x * 32 + t] += peer;
    atomicAdd(count, 1u);
    atomicAdd(fp, 0.25f);
    asm volatile("barrier.cluster.arrive; barrier.cluster.wait;" ::: "memory");
}
