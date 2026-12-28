// Small driver-only target for ncu --profile-from-start off. One profiled
// launch per input cubin, in argument order. No runtime compiler or cuBLAS.
#include <cuda.h>
#include <cudaProfiler.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void check(CUresult rc, const char *call) {
    if (rc != CUDA_SUCCESS) {
        const char *error = NULL;
        cuGetErrorString(rc, &error);
        fprintf(stderr, "%s failed (%d) %s\n", call, rc, error ? error : "");
        exit(1);
    }
}
#define CUDA(call) check((call), #call)

static uint16_t rounded(float f) {
    uint32_t u;
    memcpy(&u, &f, sizeof u);
    return (u + 0x7fff + ((u >> 16) & 1)) >> 16;
}

static float value(uint16_t x) {
    uint32_t u = (uint32_t)x << 16;
    float f;
    memcpy(&f, &u, sizeof u);
    return f;
}

static int profile(int n, int k, int count, char **images) {
    // M = N. Both inputs have N*K elements, including a single K tile.
    size_t bytes = (size_t)n * k * sizeof(uint16_t);
    uint16_t *a = malloc(bytes), *b = malloc(bytes);
    if (!a || !b)
        return 1;
    uint32_t state = 47;
    for (int i = 0; i < n * k; ++i) {
        state = 1664525u * state + 1013904223u;
        a[i] = rounded(((int)(state >> 26) - 32) / 8.0f);
        b[i] = rounded(((int)((state >> 16) & 63) - 32) / 8.0f);
    }
    CUcontext ctx;
    CUDA(cuDevicePrimaryCtxRetain(&ctx, 0));
    CUDA(cuCtxSetCurrent(ctx));
    CUdeviceptr x, y, z;
    CUDA(cuMemAlloc(&x, bytes));
    CUDA(cuMemAlloc(&y, bytes));
    CUDA(cuMemAlloc(&z, (size_t)n * n * sizeof(uint16_t)));
    CUDA(cuMemcpyHtoD(x, a, bytes));
    CUDA(cuMemcpyHtoD(y, b, bytes));
    void *args[] = {&z, &x, &y, &n, &k};
    for (int i = 0; i < count; ++i) {
        CUmodule mod;
        CUfunction kernel;
        CUDA(cuModuleLoad(&mod, images[i]));
        CUDA(cuModuleGetFunction(&kernel, mod, "_Z15bf16_gemm_4warp"));
        for (int pass = 0; pass < 2; ++pass) {
            CUDA(cuMemsetD16(z, 0x7fc1, (size_t)n * n));
            CUDA(cuCtxSynchronize());
            if (pass)
                CUDA(cuProfilerStart());
            CUDA(cuLaunchKernel(kernel, n / 128, n / 128, 1, 128, 1, 1, 0, NULL, args, NULL));
            CUDA(cuCtxSynchronize());
            if (pass)
                CUDA(cuProfilerStop());
        }
        // Sanity check after replay. The paired timing script checks every word.
        for (int j = 0; j < 32; ++j) {
            int r = j * 173 % n, col = n - 1 - (j * 401 % n);
            float sum = 0;
            for (int p = 0; p < k; ++p)
                sum += value(a[r * k + p]) * value(b[p * n + col]);
            uint16_t got;
            CUDA(cuMemcpyDtoH(&got, z + (r * n + col) * sizeof got, sizeof got));
            if (got != rounded(sum)) {
                fprintf(stderr, "%s failed at (%d, %d)\n", images[i], r, col);
                return 1;
            }
        }
        CUDA(cuModuleUnload(mod));
    }
    CUDA(cuMemFree(x));
    CUDA(cuMemFree(y));
    CUDA(cuMemFree(z));
    CUDA(cuDevicePrimaryCtxRelease(0));
    free(a);
    free(b);
    return 0;
}

int main(int argc, char **argv) {
    char *end = NULL;
    int sweep = argc > 1 && !strcmp(argv[1], "--sweep");
    long n = argc > 1 ? strtol(argv[1], &end, 10) : 0;
    long k = end && *end == 'x' ? strtol(end + 1, &end, 10) : n;
    if (argc < 3 || (!sweep && (*end || n < 128 || n > 16384 || n % 128 ||
                                k < 32 || k > 16384 || k % 32))) {
        fprintf(stderr, "usage: %s N|NxK|--sweep image.cubin [image.cubin ...]\n", argv[0]);
        return 2;
    }
    CUDA(cuInit(0));
    if (!sweep)
        return profile((int)n, (int)k, argc - 2, argv + 2);
    for (int size = 1024; size <= 8192; size *= 2)
        if (profile(size, size, argc - 2, argv + 2))
            return 1;
    return 0;
}
