// Compare per-lane BF16 fragments with sm_120's 16 x 8 x 16 instruction.
// WMMA's internal packing is target-specific. tensor.py checks every output
// element independently against dense matrices before timing this layout.
#include <cuda_bf16.h>
#include <mma.h>
#include <string.h>

namespace wmma = nvcuda::wmma;
template<int N>
__device__ __forceinline__ void tensor_body(float4 *out, const uint4 *a,
                                           const uint2 *b, const float4 *c) {
    unsigned i = 128 * blockIdx.x + threadIdx.x;
    uint4 ai = a[i];
    uint2 bi = b[i];
    float4 ci = c[i];
    wmma::fragment<wmma::matrix_a, 16, 16, 16, __nv_bfloat16, wmma::row_major> fa;
    wmma::fragment<wmma::matrix_b, 16, 16, 16, __nv_bfloat16, wmma::col_major> fb;
    wmma::fragment<wmma::accumulator, 16, 16, 16, float> fc;
    static_assert(sizeof(fa.x) == sizeof(ai) && sizeof(fb.x) == 2*sizeof(bi)
                  && sizeof(fc.x) == 2*sizeof(ci));
    memcpy(fa.x, &ai, sizeof(ai));
    // Duplicate columns 0-7 into columns 8-15. Only return the first half.
    memcpy(fb.x, &bi, sizeof(bi));
    memcpy(fb.x + 4, &bi, sizeof(bi));
    memcpy(fc.x, &ci, sizeof(ci));
    memcpy(fc.x + 4, &ci, sizeof(ci));
    #pragma unroll
    for (unsigned j = 0; j < N; ++j)
        wmma::mma_sync(fc, fa, fb, fc);
    float4 d;
    memcpy(&d, fc.x, sizeof(d));
    out[i] = d;
}

extern "C" __global__ void hmma1(float4 *out, const uint4 *a, const uint2 *b, const float4 *c) {
    tensor_body<1>(out, a, b, c);
}

extern "C" __global__ void hmma64(float4 *out, const uint4 *a, const uint2 *b, const float4 *c) {
    tensor_body<64>(out, a, b, c);
}
