// Matched reference kernels for compare_llvm.py --suite collectives.
// Launch exactly 128 threads per CTA.
using u32 = unsigned;

template<int Rounds>
__device__ __forceinline__ void warp_body(float *out, const float *src) {
    u32 i = 128 * blockIdx.x + threadIdx.x;
    const float x = src[i];
    float a = x;
    #pragma unroll
    for (int j = 0; j < Rounds; ++j) {
        #pragma unroll
        for (u32 mask = 1; mask <= 16; mask <<= 1)
            a += __shfl_xor_sync(0xffffffff, a, mask);
        if ((j + 1) % 8 == 0)
            a = __fadd_rn(__fmul_rn(a, 0x1p-40f), x);
    }
    out[i] = a;
}

extern "C" __global__ void warp_sum(float *out, const float *src) {
    warp_body<1>(out, src);
}

extern "C" __global__ void warp_chain(float *out, const float *src) {
    warp_body<64>(out, src);
}

extern "C" __global__ void reverse_block(u32 *out, const u32 *src) {
    __shared__ __align__(16) u32 tile[128];
    u32 t = threadIdx.x;
    u32 i = 128 * blockIdx.x + t;
    tile[t] = src[i] + t;
    __syncthreads();
    out[i] = tile[t ^ 127];
}
