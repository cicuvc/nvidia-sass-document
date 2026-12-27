extern "C" __global__ void global_tickets(unsigned *out, unsigned *src, unsigned shift) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    unsigned *counter = src + (i >> shift);
    unsigned a = atomicAdd(counter, 1u);
    unsigned b = atomicAdd(counter, 1u);
    unsigned c = atomicAdd(counter, 1u);
    unsigned d = atomicAdd(counter, 1u);
    unsigned total = __reduce_add_sync(0xffffffff, (a + b) + (c + d));
    if ((threadIdx.x & ((1u << shift) - 1)) == 0)
        atomicSub(counter, 4u << shift);
    out[i] = total;
}
