#include <cuda_bf16.h>
#include <cuda_pipeline.h>
#include <mma.h>
namespace wmma = nvcuda::wmma;

// One 32-thread CTA owns a complete 16x16 tile. The two asynchronous
// copies use separate commit groups, so A can be read before B completes.
template<int N>
__device__ __forceinline__ void staged(float *out, const uint4 *a, const uint4 *b) {
    __shared__ __align__(32) uint4 lhs[32], rhs[32];
    const unsigned t = threadIdx.x, i = 32 * blockIdx.x + t;
    __pipeline_memcpy_async(lhs + t, a + i, 16);
    __pipeline_commit();
    __pipeline_memcpy_async(rhs + t, b + i, 16);
    __pipeline_commit();
    wmma::fragment<wmma::matrix_a, 16, 16, 16, __nv_bfloat16, wmma::row_major> fa;
    wmma::fragment<wmma::matrix_b, 16, 16, 16, __nv_bfloat16, wmma::row_major> fb;
    wmma::fragment<wmma::accumulator, 16, 16, 16, float> fc;
    wmma::fill_fragment(fc, 0.0f);
    __pipeline_wait_prior(1);
    __syncwarp();
    wmma::load_matrix_sync(fa, reinterpret_cast<const __nv_bfloat16*>(lhs), 16);
    __pipeline_wait_prior(0);
    __syncwarp();
    wmma::load_matrix_sync(fb, reinterpret_cast<const __nv_bfloat16*>(rhs), 16);
    #pragma unroll
    for (int k = 0; k < N; ++k) wmma::mma_sync(fc, fa, fb, fc);
    wmma::store_matrix_sync(out + 256*blockIdx.x, fc, 16, wmma::mem_row_major);
}

extern "C" __global__ void staged_mma(float *out, const uint4 *a, const uint4 *b) {
    staged<1>(out, a, b);
}
extern "C" __global__ void staged_mma8(float *out, const uint4 *a, const uint4 *b) {
    staged<8>(out, a, b);
}
extern "C" __global__ void staged_mma32(float *out, const uint4 *a, const uint4 *b) {
    staged<32>(out, a, b);
}
