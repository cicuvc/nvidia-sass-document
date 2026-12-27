// Matched reference workloads for compare_llvm.py. A partial final CTA is legal.
extern "C" __global__ void vadd(float *out, const float *x, const float *y, unsigned n) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n)
        out[i] = x[i] + y[i];
}

extern "C" __global__ void imad96(unsigned *out, const unsigned *x,
                                const unsigned *y, unsigned n) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) {
        unsigned a = x[i], b = y[i];
        #pragma unroll
        for (int j = 0; j < 96; ++j)
            a = a * b + i;
        out[i] = a;
    }
}

extern "C" __global__ void ffma96(float *out, const float *x, const float *y, unsigned n) {
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) {
        float a = x[i], b = y[i];
        #pragma unroll
        for (int j = 0; j < 96; ++j)
            a = __fmaf_rn(a, b, 0.0625f);
        out[i] = a;
    }
}
