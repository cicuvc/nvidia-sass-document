// Preserve IEEE divide and square root. Inspect both short and chained paths.
template <unsigned Rounds> __device__ float quotient(float x, float y) {
    #pragma unroll
    for (unsigned j = 0; j < Rounds; ++j)
        x = __fdiv_rn(x, y);
    return x;
}

template <unsigned Rounds> __device__ float root(float x) {
    #pragma unroll
    for (unsigned j = 0; j < Rounds; ++j)
        x = __fsqrt_rn(x);
    return x;
}

extern "C" __global__ void fdiv32(float* out, const float* x, const float* y) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    out[i] = quotient<1>(x[i], y[i]);
}

extern "C" __global__ void fdiv32x8(float* out, const float* x, const float* y) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    out[i] = quotient<8>(x[i], y[i]);
}

extern "C" __global__ void sqrt32(float* out, const float* x) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    out[i] = root<1>(x[i]);
}

extern "C" __global__ void sqrt32x8(float* out, const float* x) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    out[i] = root<8>(x[i]);
}
