// constprobe.cu — ordinary CUDA Driver API phases around a user __constant__.
//
// Usage: constprobe path/to/constprobe.cubin
// The only device address used for a copy is the symbol address returned by
// cuModuleGetGlobal.  No trace address is dereferenced.
#include <cuda.h>
#include <dlfcn.h>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>

typedef void (*mark_fn)(const char *);
static mark_fn get_mark()
{
    static mark_fn f = (mark_fn)dlsym(RTLD_DEFAULT, "nvtrace_mark");
    return f;
}
#define MARK(msg) do { mark_fn f = get_mark(); if (f) f(msg); } while (0)

static bool check(CUresult rc, const char *what)
{
    if (rc == CUDA_SUCCESS) return true;
    const char *why = nullptr;
    cuGetErrorString(rc, &why);
    fprintf(stderr, "%s: CUDA error %d (%s)\n",
            what, (int)rc, why ? why : "?");
    return false;
}

static bool launch_and_check(CUfunction fn, CUdeviceptr dout,
                             const char *phase, uint64_t param64,
                             uint32_t param32, const uint32_t expect[4],
                             uint64_t got_out[6])
{
    MARK(phase);
    void *args[] = {&dout, &param64, &param32};
    if (!check(cuLaunchKernel(fn, 1, 1, 1, 1, 1, 1, 0, nullptr, args, nullptr),
               "cuLaunchKernel"))
        return false;
    if (!check(cuCtxSynchronize(), "cuCtxSynchronize after launch"))
        return false;

    uint64_t got[6] = {};
    if (!check(cuMemcpyDtoH(got, dout, sizeof(got)), "cuMemcpyDtoH"))
        return false;
    const uint64_t want[6] = {
        param32, param64, expect[0], expect[1], expect[2], expect[3]
    };
    for (unsigned i = 0; i < 6; ++i) {
        if (got[i] != want[i]) {
            fprintf(stderr,
                    "%s mismatch slot=%u got=%#llx want=%#llx\n",
                    phase, i, (unsigned long long)got[i],
                    (unsigned long long)want[i]);
            return false;
        }
    }
    memcpy(got_out, got, sizeof(got));
    return true;
}

static bool write_readback(CUdeviceptr sym, size_t sym_size,
                           const uint64_t param64[2],
                           const uint32_t param32[2],
                           const uint64_t got[2][6], bool *written)
{
    *written = false;
    const char *dir = getenv("NVTRACE_DUMP_DIR");
    if (!dir || !*dir) return true;

    char path[1024];
    int n = snprintf(path, sizeof(path), "%s/constprobe-readback.bin", dir);
    if (n < 0 || n >= (int)sizeof(path)) {
        fprintf(stderr, "readback path too long\n");
        return false;
    }
    FILE *f = fopen(path, "wb");
    if (!f) {
        perror(path);
        return false;
    }

    const uint32_t header[4] = {0x43423043u, 1u, 2u, 6u};
    const uint64_t full_sym = (uint64_t)sym;
    const uint32_t size32 = (uint32_t)sym_size;
    const uint32_t zero = 0;
    bool ok = fwrite(header, sizeof(header), 1, f) == 1 &&
              fwrite(&full_sym, sizeof(full_sym), 1, f) == 1 &&
              fwrite(&size32, sizeof(size32), 1, f) == 1 &&
              fwrite(&zero, sizeof(zero), 1, f) == 1;
    for (unsigned phase = 0; phase < 2; ++phase) {
        ok = ok && fwrite(&param64[phase], sizeof(param64[phase]), 1, f) == 1;
        ok = ok && fwrite(&param32[phase], sizeof(param32[phase]), 1, f) == 1;
        ok = ok && fwrite(&zero, sizeof(zero), 1, f) == 1;
        ok = ok && fwrite(got[phase], sizeof(got[phase]), 1, f) == 1;
    }
    ok = (fclose(f) == 0) && ok;
    if (!ok) fprintf(stderr, "failed to write %s\n", path);
    *written = ok;
    return ok;
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s CONSTPROBE.cubin\n", argv[0]);
        return 2;
    }

    MARK("constprobe start");
    CUdevice dev;
    CUcontext ctx;
    CUmodule mod;
    CUfunction fn;
    CUdeviceptr sym = 0;
    size_t sym_size = 0;
    if (!check(cuInit(0), "cuInit") ||
        !check(cuDeviceGet(&dev, 0), "cuDeviceGet") ||
        !check(cuDevicePrimaryCtxRetain(&ctx, dev),
               "cuDevicePrimaryCtxRetain") ||
        !check(cuCtxSetCurrent(ctx), "cuCtxSetCurrent"))
        return 1;

    MARK("constprobe module load begin");
    if (!check(cuModuleLoad(&mod, argv[1]), "cuModuleLoad") ||
        !check(cuModuleGetFunction(&fn, mod, "const_probe"),
               "cuModuleGetFunction") ||
        !check(cuModuleGetGlobal(&sym, &sym_size, mod, "user_const"),
               "cuModuleGetGlobal"))
        return 1;
    MARK("constprobe module load end");
    printf("module_loaded user_const=%#llx size=%zu\n",
           (unsigned long long)sym, sym_size);
    if (sym_size != 4 * sizeof(uint32_t)) {
        fprintf(stderr, "unexpected user_const size %zu\n", sym_size);
        return 1;
    }

    CUdeviceptr dout = 0;
    if (!check(cuMemAlloc(&dout, 6 * sizeof(uint64_t)), "cuMemAlloc") ||
        !check(cuMemsetD8(dout, 0, 6 * sizeof(uint64_t)), "cuMemsetD8"))
        return 1;

    const uint32_t initial[4] = {
        0x11111111u, 0x22222222u, 0x33333333u, 0x44444444u
    };
    const uint64_t param64[2] = {
        0xcba0000000010000ull, 0xcba0000000010001ull
    };
    const uint32_t param32[2] = {0xcb000001u, 0xcb000002u};
    uint64_t got[2][6] = {};
    if (!launch_and_check(fn, dout, "constprobe launch initial",
                          param64[0], param32[0], initial, got[0]))
        return 1;

    const uint32_t updated[4] = {
        0xdeadbeefu, 0xcafebabeu, 0x13579bdfu, 0x2468ace0u
    };
    MARK("constprobe update begin");
    if (!check(cuMemcpyHtoD(sym, updated, sizeof(updated)),
               "cuMemcpyHtoD(user_const)") ||
        !check(cuCtxSynchronize(), "cuCtxSynchronize after update"))
        return 1;
    MARK("constprobe update end");

    if (!launch_and_check(fn, dout, "constprobe launch updated",
                          param64[1], param32[1], updated, got[1]))
        return 1;

    bool wrote = false;
    const bool wrote_ok =
        write_readback(sym, sym_size, param64, param32, got, &wrote);
    if (!wrote_ok) return 1;
    MARK("constprobe done");
    printf("sync=OK before=initial after=updated readback=%s\n",
           wrote ? "written" : "skipped");
    cuMemFree(dout);
    cuModuleUnload(mod);
    cuDevicePrimaryCtxRelease(dev);
    return 0;
}
