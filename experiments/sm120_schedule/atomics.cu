using u32 = unsigned;

extern "C" __global__ void add_pair(u32* out, u32* src) {
    u32 i = 128 * blockIdx.x + threadIdx.x;
    u32 delta = i + 1;
    u32 a = atomicAdd(src + i, delta);
    u32 b = atomicSub(src + i, delta);
    out[i] = a + b;
}

extern "C" __global__ void cas_pair(u32* out, u32* src) {
    u32 i = 128 * blockIdx.x + threadIdx.x;
    u32 delta = i + 1;
    u32 a = atomicCAS(src + i, 0, delta);
    u32 b = atomicCAS(src + i, delta, 0);
    out[i] = a + b;
}

extern "C" __global__ void warp_tickets(u32* out) {
    __shared__ u32 tickets[4];
    u32 w = threadIdx.x >> 5;
    u32 i = 128 * blockIdx.x + threadIdx.x;
    if ((threadIdx.x & 31) == 0)
        tickets[w] = 0;
    __syncthreads();
    u32 first = atomicAdd(tickets + w, 1u);
    u32 second = atomicAdd(tickets + w, 1u);
    u32 third = atomicAdd(tickets + w, 1u);
    u32 fourth = atomicAdd(tickets + w, 1u);
    out[i] = __reduce_add_sync(0xffffffff, first + second + third + fourth);
}

extern "C" __global__ void global_tickets(u32* out, u32* src) {
    u32 i = 128 * blockIdx.x + threadIdx.x;
    u32 w = i >> 5;
    u32 first = atomicAdd(src + w, 1u);
    u32 second = atomicAdd(src + w, 1u);
    u32 third = atomicAdd(src + w, 1u);
    u32 fourth = atomicAdd(src + w, 1u);
    u32 sum = __reduce_add_sync(0xffffffff, first + second + third + fourth);
    if ((threadIdx.x & 31) == 0)
        atomicSub(src + w, 128u);
    out[i] = sum;
}
