// Independent tiles. Every CTA has 128 threads.
using u32 = unsigned;

__device__ __forceinline__ float inner(const float4* x, const float4* y, u32 i) {
    float4 a = x[i], b = y[i];
    float sum = __fmul_rn(a.x, b.x);
    sum = __fmaf_rn(a.y, b.y, sum);
    sum = __fmaf_rn(a.z, b.z, sum);
    sum = __fmaf_rn(a.w, b.w, sum);
    #pragma unroll
    for (u32 j = 1; j <= 16; j <<= 1)
        sum = __fadd_rn(sum, __shfl_xor_sync(0xffffffff, sum, j));
    return sum;
}

extern "C" __global__ void warp_dot(float* out, const float4* x, const float4* y) {
    u32 i = blockIdx.x * 128 + threadIdx.x;
    float sum = inner(x, y, i);
    if ((i & 31) == 0)
        out[i >> 5] = sum;
}

extern "C" __global__ void block_dot(float* out, const float4* x, const float4* y) {
    __shared__ float partial[4];
    u32 i = blockIdx.x * 128 + threadIdx.x;
    u32 lane = threadIdx.x & 31;
    float sum = inner(x, y, i);
    if (lane == 0)
        partial[threadIdx.x >> 5] = sum;
    __syncthreads();
    float v = lane < 4 ? partial[lane] : 0.f;
    v = __fadd_rn(v, __shfl_xor_sync(0xffffffff, v, 1));
    v = __fadd_rn(v, __shfl_xor_sync(0xffffffff, v, 2));
    if (threadIdx.x == 0)
        out[blockIdx.x] = v;
}

template<int N>
__device__ __forceinline__ void transpose(u32* out, const u32* src) {
    __shared__ u32 tile[N][N + 1];
    u32 row = threadIdx.x / N;
    u32 col = threadIdx.x % N;
    u32 i = blockIdx.x * N * N + threadIdx.x;
    #pragma unroll
    for (int j = 0; j < N * N / 128; ++j)
        tile[row + j * (128 / N)][col] = src[i + j * 128];
    __syncthreads();
    #pragma unroll
    for (int j = 0; j < N * N / 128; ++j)
        out[i + j * 128] = tile[col][row + j * (128 / N)];
}

extern "C" __global__ void transpose16(u32* out, const u32* src) {
    transpose<16>(out, src);
}

extern "C" __global__ void transpose32(u32* out, const u32* src) {
    transpose<32>(out, src);
}

extern "C" __global__ void gemm16k8(float* out, const float* a, const float* b) {
    __shared__ float sa[16][8], sb[8][16];
    u32 t = threadIdx.x;
    u32 row = t >> 4, col = t & 15;
    u32 base = 128 * blockIdx.x;
    sa[t >> 3][t & 7] = a[base+t];
    sb[row][col] = b[base+t];
    __syncthreads();
    float x = 0.f, y = 0.f;
    #pragma unroll
    for (int k = 0; k < 8; ++k) {
        x = __fmaf_rn(sa[row][k], sb[k][col], x);
        y = __fmaf_rn(sa[row+8][k], sb[k][col], y);
    }
    out[base*2+t] = x;
    out[base*2+t+128] = y;
}
