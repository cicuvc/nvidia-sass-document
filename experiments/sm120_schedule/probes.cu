// Native controls for the sm120 fixed-order scheduling comparison.
// Every entry writes a separate buffer. Launch exactly 128 threads per CTA.
using u32 = unsigned;
constexpr unsigned threads = 128;
constexpr unsigned planes = 16;

__device__ __forceinline__ u32 lane() {
    return blockIdx.x * threads + threadIdx.x;
}

// Measure the exposed dependency chain at low occupancy and under contention.
extern "C" __global__ void imad_chain(const u32 *input, u32 *output, u32 rounds) {
    u32 i = lane();
    u32 x = input[i];
    const u32 multiplier = x | 1;
    #pragma unroll 1
    for (u32 r = 0; r < rounds; ++r) {
        #pragma unroll
        for (int j = 0; j < 32; ++j)
            x = x * multiplier + i;
    }
    output[i] = x;
}

extern "C" __global__ void mix_chain(const u32 *input, u32 *output, u32 rounds) {
    u32 i = lane();
    u32 x = input[i];
    #pragma unroll 1
    for (u32 r = 0; r < rounds; ++r) {
        #pragma unroll
        for (int j = 0; j < 16; ++j) {
            x = ((x << 13) | (x >> 19)) ^ input[i];
            x = x * 1664525u + i;
        }
    }
    output[i] = x;
}

// Keep float input finite. The independent chains use different addends.
template<unsigned N>
__device__ __forceinline__ u32 fma_body(u32 input, u32 rounds) {
    float acc[N];
    #pragma unroll
    for (unsigned j = 0; j < N; ++j)
        acc[j] = float((input >> (3*j)) & 1023) + 1.0f;
    #pragma unroll 1
    for (u32 r = 0; r < rounds; ++r) {
        #pragma unroll
        for (int k = 0; k < 32 / N; ++k) {
            #pragma unroll
            for (unsigned j = 0; j < N; ++j)
                acc[j] = __fmaf_rn(acc[j], 0.9999f, float(j + 1));
        }
    }
    u32 x = 0;
    #pragma unroll
    for (unsigned j = 0; j < N; ++j)
        x ^= __float_as_uint(acc[j]);
    return x;
}

extern "C" __global__ void fma_chain(const u32 *input, u32 *output, u32 rounds) {
    u32 i = lane();
    output[i] = fma_body<1>(input[i], rounds);
}

extern "C" __global__ void fma_ilp(const u32 *input, u32 *output, u32 rounds) {
    u32 i = lane();
    output[i] = fma_body<8>(input[i], rounds);
}

// Sixteen coalesced independent loads at constant offsets.
__device__ __forceinline__ u32 reduce_tile(const u32 *input, u32 tile) {
    u32 i = (tile * planes) * threads + threadIdx.x;
    u32 sum = 0;
    #pragma unroll
    for (unsigned j = 0; j < planes; ++j)
        sum += input[i + j * threads];
    return sum;
}

extern "C" __global__ void load_burst(const u32 *input, u32 *output, u32 /*rounds*/) {
    output[lane()] = reduce_tile(input, blockIdx.x);
}

extern "C" __global__ void load_loop(const u32 *input, u32 *output, u32 rounds) {
    u32 sum = 0;
    #pragma unroll 1
    for (u32 r = 0; r < rounds; ++r) {
        const u32 tile = (blockIdx.x + r) & (gridDim.x - 1);
        sum += reduce_tile(input, tile);
    }
    output[lane()] = sum;
}

extern "C" __global__ void warp_shuffle(const u32 *input, u32 *output, u32 rounds) {
    u32 i = lane();
    u32 x = input[i];
    #pragma unroll 1
    for (u32 r = 0; r < rounds; ++r) {
        #pragma unroll
        for (u32 j = 1; j <= 16; j *= 2)
            x = __shfl_xor_sync(0xffffffff, x, j) * 2u + x + i;
    }
    output[i] = x;
}

extern "C" __global__ void cta_exchange(const u32 *input, u32 *output, u32 rounds) {
    __shared__ u32 tmp[threads];
    u32 i = lane();
    u32 x = input[i];
    #pragma unroll 1
    for (u32 r = 0; r < rounds; ++r) {
        tmp[threadIdx.x] = x;
        __syncthreads();
        x = tmp[threadIdx.x ^ 69] * 2u + x + i;
        __syncthreads();
    }
    output[i] = x;
}
