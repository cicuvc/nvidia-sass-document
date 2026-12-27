using u32 = unsigned;

extern "C" __global__ void reduce_tail(u32 *out, const u32 *input, u32 n) {
    __shared__ u32 partials[4];
    unsigned t = threadIdx.x;
    unsigned i = blockIdx.x * 128 + t;
    u32 x = i < n ? input[i] : 0;
    u32 s = __reduce_add_sync(0xffffffff, x);
    if ((t & 31) == 0)
        partials[t >> 5] = s;
    __syncthreads();
    u32 v = t < 4 ? partials[t] : 0;
    u32 total = __reduce_add_sync(0xffffffff, v);
    if (t == 0)
        out[blockIdx.x] = total;
}

extern "C" __global__ void imad_loop(u32 *out, const u32 *input, u32 rounds) {
    u32 i = 128 * blockIdx.x + threadIdx.x;
    u32 x = input[i];
    u32 mul = x | 1;
    #pragma unroll 1
    for (u32 j = 0; j < rounds; ++j) {
        #pragma unroll
        for (u32 k = 0; k < 32; ++k)
            x = x * mul + i;
    }
    out[i] = x;
}

extern "C" __global__ void ffma_loop(float *out, const float *input, u32 rounds) {
    u32 i = 128 * blockIdx.x + threadIdx.x;
    float x = input[i];
    #pragma unroll 1
    for (u32 j = 0; j < rounds; ++j) {
        #pragma unroll
        for (u32 k = 0; k < 32; ++k)
            x = __fmaf_rn(x, 0.9999f, 1.0f);
    }
    out[i] = x;
}

extern "C" __global__ void warp_loop(u32 *out, const u32 *input, u32 rounds) {
    u32 i = 128 * blockIdx.x + threadIdx.x;
    u32 x = input[i];
    #pragma unroll 1
    for (u32 j = 0; j < rounds; ++j) {
        #pragma unroll
        for (u32 k = 1; k < 32; k <<= 1)
            x = __shfl_xor_sync(0xffffffff, x, k) * 2u + x + i;
    }
    out[i] = x;
}
