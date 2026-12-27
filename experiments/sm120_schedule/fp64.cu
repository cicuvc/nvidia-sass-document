// The helper code generated for strict division and square root is left intact.
template <unsigned N, bool Divide>
__device__ __forceinline__ double chain(double x, double y) {
    #pragma unroll
    for (unsigned j = 0; j < N; ++j)
        x = Divide ? __ddiv_rn(x, y) : __dsqrt_rn(x);
    return x;
}

extern "C" __global__ void fdiv64(double *out, const double *x, const double *y) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    out[i] = chain<1, true>(x[i], y[i]);
}

extern "C" __global__ void fdiv64x4(double *out, const double *x, const double *y) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    out[i] = chain<4, true>(x[i], y[i]);
}

extern "C" __global__ void sqrt64(double *out, const double *x) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    out[i] = chain<1, false>(x[i], 0.0);
}

extern "C" __global__ void sqrt64x4(double *out, const double *x) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    out[i] = chain<4, false>(x[i], 0.0);
}

extern "C" __global__ void fma64x32(double *out, const double *x, const double *y) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    double a = x[i], b = y[i];
    #pragma unroll
    for (unsigned j = 0; j < 32; ++j)
        a = __fma_rn(a, b, 0.0625);
    out[i] = a;
}
