// Full 128-thread CTAs. Inputs and outputs use distinct arrays.
#include <cuda_fp16.h>
#include <cuda_bf16.h>

__device__ __forceinline__ unsigned index_of_lane() {
    return 128 * blockIdx.x + threadIdx.x;
}

template<class Pair>
__device__ __forceinline__ void pair_chain(Pair *out, const Pair *x, const Pair *y) {
    unsigned i = index_of_lane();
    Pair a = x[i], b = y[i], v = a;
    #pragma unroll
    for (int j = 0; j < 96; ++j)
        v = __hfma2(v, b, a);
    out[i] = v;
}

extern "C" __global__ void half2_chain(__half2 *out, const __half2 *x, const __half2 *y) {
    pair_chain(out, x, y);
}

extern "C" __global__ void bf16_chain(__nv_bfloat162 *out, const __nv_bfloat162 *x,
                                     const __nv_bfloat162 *y) {
    pair_chain(out, x, y);
}

extern "C" __global__ void float4_chain(float4 *out, const float4 *x, const float4 *y) {
    unsigned i = index_of_lane();
    float4 a = x[i], b = y[i], v = a;
    #pragma unroll
    for (int j = 0; j < 32; ++j) {
        v.x = __fmaf_rn(v.x, b.x, a.x);
        v.y = __fmaf_rn(v.y, b.y, a.y);
        v.z = __fmaf_rn(v.z, b.z, a.z);
        v.w = __fmaf_rn(v.w, b.w, a.w);
    }
    out[i] = v;
}

extern "C" __global__ void short_mix(unsigned *out, const short *x, const unsigned char *y) {
    unsigned start = 1024 * blockIdx.x + threadIdx.x;
    unsigned v = index_of_lane();
    #pragma unroll
    for (int j = 0; j < 8; ++j)
        v = v * y[start + 128*j] + x[start + 128*j];
    out[index_of_lane()] = v;
}

extern "C" __global__ void half_convert(__half2 *out, const float2 *x, const float2 *y) {
    unsigned i = index_of_lane();
    float2 a = x[i], b = y[i];
    out[i] = __floats2half2_rn(a.x + b.x, a.y + b.y);
}

extern "C" __global__ void bf16_convert(__nv_bfloat162 *out, const float2 *x, const float2 *y) {
    unsigned i = index_of_lane();
    float2 a = x[i], b = y[i];
    out[i] = __floats2bfloat162_rn(a.x + b.x, a.y + b.y);
}
