// constalias.cu — read a __constant__ symbol via copy-engine D2H and LDG.
//
// Usage: constalias path/to/constalias.cubin
// The tested address is only the value returned by cuModuleGetGlobal; no
// trace-derived or hand-decoded address is passed back to CUDA.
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

static CUresult last(CUresult rc, const char *what)
{
    if (rc == CUDA_SUCCESS) return rc;
    const char *why = nullptr;
    cuGetErrorString(rc, &why);
    fprintf(stderr, "%s: CUDA error %d (%s)\n",
            what, (int)rc, why ? why : "?");
    return rc;
}

static bool check(CUresult rc, const char *what)
{
    return last(rc, what) == CUDA_SUCCESS;
}

static bool same_words(const uint32_t got[4], const uint32_t want[4])
{
    for (unsigned i = 0; i < 4; ++i)
        if (got[i] != want[i]) return false;
    return true;
}

static bool d2h_check(CUdeviceptr sym, const uint32_t want[4],
                      uint32_t got[4], const char *what)
{
    CUresult rc = cuMemcpyDtoH(got, sym, 4 * sizeof(uint32_t));
    if (!check(rc, what)) return false;
    if (!same_words(got, want)) {
        fprintf(stderr, "%s mismatch: %08x %08x %08x %08x\n",
                what, got[0], got[1], got[2], got[3]);
        return false;
    }
    return true;
}

static bool ldg_check(CUfunction fn, CUdeviceptr dout, CUdeviceptr sym,
                      const uint32_t want[4], const char *what)
{
    if (!check(cuMemsetD8(dout, 0, 8 * sizeof(uint64_t)),
               "cuMemsetD8 before LDG")) return false;
    void *args[] = {&sym, &dout};
    if (!check(cuLaunchKernel(fn, 1, 1, 1, 1, 1, 1, 0, nullptr, args, nullptr),
               "cuLaunchKernel ldg_probe")) return false;
    if (!check(cuCtxSynchronize(), "cuCtxSynchronize after LDG"))
        return false;

    uint64_t got64[8] = {};
    if (!check(cuMemcpyDtoH(got64, dout, sizeof(got64)),
               "cuMemcpyDtoH LDG result")) return false;
    for (unsigned i = 0; i < 4; ++i) {
        if (got64[i] != want[i] || got64[i + 4] != want[i]) {
            fprintf(stderr,
                    "%s mismatch slot=%u ldg=%#llx ldc=%#llx want=%#x\n",
                    what, i, (unsigned long long)got64[i],
                    (unsigned long long)got64[i + 4], want[i]);
            return false;
        }
    }
    return true;
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s CONSTALIAS.cubin\n", argv[0]);
        return 2;
    }

    const uint32_t initial[4] = {
        0x11111111u, 0x22222222u, 0x33333333u, 0x44444444u
    };
    const uint32_t updated[4] = {
        0xdeadbeefu, 0xcafebabeu, 0x13579bdfu, 0x2468ace0u
    };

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
        !check(cuCtxSetCurrent(ctx), "cuCtxSetCurrent") ||
        !check(cuModuleLoad(&mod, argv[1]), "cuModuleLoad") ||
        !check(cuModuleGetFunction(&fn, mod, "ldg_probe"),
               "cuModuleGetFunction") ||
        !check(cuModuleGetGlobal(&sym, &sym_size, mod, "alias_const"),
               "cuModuleGetGlobal"))
        return 1;
    if (sym_size != 4 * sizeof(uint32_t)) {
        fprintf(stderr, "unexpected alias_const size %zu\n", sym_size);
        return 1;
    }
    printf("module_loaded alias_const=%#llx size=%zu\n",
           (unsigned long long)sym, sym_size);

    int mem_type = -1;
    CUresult mem_rc = cuPointerGetAttribute(
        &mem_type, CU_POINTER_ATTRIBUTE_MEMORY_TYPE, sym);
    if (mem_rc == CUDA_SUCCESS)
        printf("pointer_memory_type=%d\n", mem_type);
    else
        printf("pointer_memory_type=unavailable_rc_%d\n", (int)mem_rc);
    (void)mem_rc;

    CUdeviceptr range_base = 0;
    size_t range_size = 0;
    CUresult range_rc =
        cuMemGetAddressRange(&range_base, &range_size, sym);
    if (range_rc == CUDA_SUCCESS)
        printf("address_range=%#llx size=%zu\n",
               (unsigned long long)range_base, range_size);
    else
        printf("address_range=unavailable_rc_%d\n", (int)range_rc);
    (void)range_rc;

    CUdeviceptr dout = 0;
    if (!check(cuMemAlloc(&dout, 8 * sizeof(uint64_t)), "cuMemAlloc"))
        return 1;

    MARK("constalias initial");
    uint32_t got[4] = {};
    const bool d2h_initial =
        d2h_check(sym, initial, got, "D2H initial");
    const bool ldg_initial =
        ldg_check(fn, dout, sym, initial, "LDG initial");

    MARK("constalias update");
    if (!check(cuMemcpyHtoD(sym, updated, sizeof(updated)),
               "cuMemcpyHtoD alias_const") ||
        !check(cuCtxSynchronize(), "cuCtxSynchronize after update"))
        return 1;

    MARK("constalias updated");
    const bool d2h_updated =
        d2h_check(sym, updated, got, "D2H updated");
    const bool ldg_updated =
        ldg_check(fn, dout, sym, updated, "LDG updated");

    printf("d2h_initial=%s ldg_initial=%s d2h_updated=%s ldg_updated=%s\n",
           d2h_initial ? "OK" : "FAIL", ldg_initial ? "OK" : "FAIL",
           d2h_updated ? "OK" : "FAIL", ldg_updated ? "OK" : "FAIL");
    MARK("constalias done");

    cuMemFree(dout);
    cuModuleUnload(mod);
    cuDevicePrimaryCtxRelease(dev);
    return (d2h_initial && ldg_initial && d2h_updated && ldg_updated)
               ? 0 : 1;
}
