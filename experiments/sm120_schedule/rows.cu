// Four consecutive finite values per lane, one 128-element row per warp.
__device__ __forceinline__ float row_max(float4 x) {
    float m = fmaxf(fmaxf(x.x, x.y), fmaxf(x.z, x.w));
    #pragma unroll
    for (int delta = 1; delta < 32; delta *= 2)
        m = fmaxf(m, __shfl_xor_sync(0xffffffffU, m, delta));
    return m;
}

__device__ __forceinline__ float row_sum(float4 x) {
    float s = (x.x + x.y) + (x.z + x.w);
    #pragma unroll
    for (int delta = 1; delta < 32; delta *= 2)
        s += __shfl_xor_sync(0xffffffffU, s, delta);
    return s;
}

extern "C" __global__ void rowmax128(float *out, const float4 *src) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    out[i] = row_max(src[i]);
}

extern "C" __global__ void rowsum128(float *out, const float4 *src) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    out[i] = row_sum(src[i]);
}

extern "C" __global__ void softmax128(float4 *out, const float4 *src) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    float4 x = src[i];
    float m = row_max(x);
    float4 v = make_float4(__expf(x.x - m), __expf(x.y - m),
                           __expf(x.z - m), __expf(x.w - m));
    float inv = __fdividef(1.0f, row_sum(v));
    out[i] = make_float4(v.x * inv, v.y * inv, v.z * inv, v.w * inv);
}
