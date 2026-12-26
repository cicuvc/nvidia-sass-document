// paramcheck.cu — correlate ordinary CUDA kernel parameters with captured CB0.
//
// Each process submits one warm-up and one measured launch.  Every field in
// the by-value parameter struct has a marker derived from the parameter byte
// offset and a launch token.  The kernel writes all semantic fields back to
// device memory so the same launch can be checked three ways:
//   ELF KPARAM_INFO -> captured inline DMA bytes -> GPU read-back.
#include <cuda_runtime.h>
#include <dlfcn.h>

#include <cstddef>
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

// 48 B by-value struct followed by an 8 B pointer parameter: total 56 B.
// All bytes in the struct are explicit so no C++ padding byte is unaccounted
// for.  The three "wire" bytes are transferred but intentionally not read by
// the kernel; they distinguish transport bytes from semantic fields.
struct Params {
    uint8_t  b0;       // +0x00
    uint8_t  wire1;    // +0x01
    uint16_t h2;       // +0x02
    uint32_t w4;       // +0x04
    uint64_t q8;       // +0x08
    uint16_t h16;      // +0x10
    uint8_t  b18;      // +0x12
    uint8_t  wire19;   // +0x13
    uint32_t w20;      // +0x14
    uint32_t w24;      // +0x18
    uint8_t  b28;      // +0x1c
    uint8_t  wire29;   // +0x1d
    uint16_t h30;      // +0x1e
    uint32_t w32;      // +0x20
    uint32_t w36;      // +0x24
    uint64_t q40;      // +0x28
};

static_assert(offsetof(Params, b0)     == 0x00, "b0 offset");
static_assert(offsetof(Params, wire1)  == 0x01, "wire1 offset");
static_assert(offsetof(Params, h2)     == 0x02, "h2 offset");
static_assert(offsetof(Params, w4)     == 0x04, "w4 offset");
static_assert(offsetof(Params, q8)     == 0x08, "q8 offset");
static_assert(offsetof(Params, h16)    == 0x10, "h16 offset");
static_assert(offsetof(Params, b18)    == 0x12, "b18 offset");
static_assert(offsetof(Params, wire19) == 0x13, "wire19 offset");
static_assert(offsetof(Params, w20)    == 0x14, "w20 offset");
static_assert(offsetof(Params, w24)    == 0x18, "w24 offset");
static_assert(offsetof(Params, b28)    == 0x1c, "b28 offset");
static_assert(offsetof(Params, wire29) == 0x1d, "wire29 offset");
static_assert(offsetof(Params, h30)    == 0x1e, "h30 offset");
static_assert(offsetof(Params, w32)    == 0x20, "w32 offset");
static_assert(offsetof(Params, w36)    == 0x24, "w36 offset");
static_assert(offsetof(Params, q40)    == 0x28, "q40 offset");
static_assert(sizeof(Params) == 48, "parameter struct size");

enum Slot {
    S_B0, S_H2, S_W4, S_Q8, S_H16, S_B18, S_W20,
    S_W24, S_B28, S_H30, S_W32, S_W36, S_Q40, S_COUNT
};

static uint32_t mark32(unsigned offset, unsigned token)
{
    return 0xcba00000u | ((offset & 0xffu) << 8) | (token & 0x0fu);
}

static uint16_t mark16(unsigned offset, unsigned token)
{
    return (uint16_t)(0x9000u | ((token & 0x0fu) << 6) | (offset & 0x3fu));
}

static uint8_t mark8(unsigned id, unsigned token)
{
    return (uint8_t)(((token & 0x0fu) << 4) | (id & 0x0fu));
}

static uint64_t mark64(unsigned offset, unsigned token)
{
    return ((uint64_t)mark32(offset + 4, token) << 32) |
           (uint64_t)mark32(offset, token);
}

static Params make_params(unsigned token)
{
    Params p;
    p.b0     = mark8(1, token);
    p.wire1  = mark8(2, token);
    p.h2     = mark16(0x02, token);
    p.w4     = mark32(0x04, token);
    p.q8     = mark64(0x08, token);
    p.h16    = mark16(0x10, token);
    p.b18    = mark8(6, token);
    p.wire19 = mark8(7, token);
    p.w20    = mark32(0x14, token);
    p.w24    = mark32(0x18, token);
    p.b28    = mark8(9, token);
    p.wire29 = mark8(10, token);
    p.h30    = mark16(0x1e, token);
    p.w32    = mark32(0x20, token);
    p.w36    = mark32(0x24, token);
    p.q40    = mark64(0x28, token);
    return p;
}

__global__ void check_params(Params p, uint64_t *out)
{
    // One thread is launched.  One output slot per semantic field makes the
    // compiler materialize each parameter value without arithmetic folding.
    out[S_B0]  = p.b0;
    out[S_H2]  = p.h2;
    out[S_W4]  = p.w4;
    out[S_Q8]  = p.q8;
    out[S_H16] = p.h16;
    out[S_B18] = p.b18;
    out[S_W20] = p.w20;
    out[S_W24] = p.w24;
    out[S_B28] = p.b28;
    out[S_H30] = p.h30;
    out[S_W32] = p.w32;
    out[S_W36] = p.w36;
    out[S_Q40] = p.q40;
}

static void expected_outputs(const Params &p, uint64_t out[S_COUNT])
{
    out[S_B0]  = p.b0;
    out[S_H2]  = p.h2;
    out[S_W4]  = p.w4;
    out[S_Q8]  = p.q8;
    out[S_H16] = p.h16;
    out[S_B18] = p.b18;
    out[S_W20] = p.w20;
    out[S_W24] = p.w24;
    out[S_B28] = p.b28;
    out[S_H30] = p.h30;
    out[S_W32] = p.w32;
    out[S_W36] = p.w36;
    out[S_Q40] = p.q40;
}

static bool write_readback(const uint64_t host[S_COUNT * 2],
                           unsigned first_token, bool *written)
{
    *written = false;
    const char *dir = getenv("NVTRACE_DUMP_DIR");
    if (!dir || !*dir) return true;

    char path[1024];
    int n = snprintf(path, sizeof(path), "%s/paramcheck-readback.bin", dir);
    if (n < 0 || n >= (int)sizeof(path)) {
        fprintf(stderr, "readback path too long\n");
        return false;
    }
    FILE *f = fopen(path, "wb");
    if (!f) {
        perror(path);
        return false;
    }

    const uint32_t header[4] = {0x43423050u, 1u, 2u, S_COUNT};
    bool ok = fwrite(header, sizeof(header), 1, f) == 1;
    for (unsigned phase = 0; phase < 2; ++phase) {
        const uint32_t token = first_token + phase;
        ok = ok && fwrite(&token, sizeof(token), 1, f) == 1;
        ok = ok && fwrite(&host[phase * S_COUNT], sizeof(uint64_t), S_COUNT, f)
                 == S_COUNT;
    }
    ok = (fclose(f) == 0) && ok;
    if (!ok) fprintf(stderr, "failed to write %s\n", path);
    *written = ok;
    return ok;
}

int main(int argc, char **argv)
{
    const unsigned salt = argc > 1 ? (unsigned)strtoul(argv[1], nullptr, 0) : 0;
    if (salt > 7) {
        fprintf(stderr, "salt must be in [0,7]\n");
        return 2;
    }
    const unsigned first_token = salt * 2;

    MARK("paramcheck start");
    cudaFree(0);
    uint64_t *dout = nullptr;
    cudaError_t e = cudaMalloc(&dout, sizeof(uint64_t) * S_COUNT * 2);
    if (e != cudaSuccess) {
        fprintf(stderr, "cudaMalloc: %s\n", cudaGetErrorString(e));
        return 1;
    }
    e = cudaMemset(dout, 0, sizeof(uint64_t) * S_COUNT * 2);
    if (e != cudaSuccess) {
        fprintf(stderr, "cudaMemset: %s\n", cudaGetErrorString(e));
        return 1;
    }

    Params params[2] = {
        make_params(first_token),
        make_params(first_token + 1),
    };
    MARK("paramcheck warm submit");
    check_params<<<1, 1>>>(params[0], dout);
    MARK("paramcheck formal submit");
    check_params<<<1, 1>>>(params[1], dout + S_COUNT);

    e = cudaDeviceSynchronize();
    if (e != cudaSuccess) {
        fprintf(stderr, "sync: %s\n", cudaGetErrorString(e));
        return 1;
    }

    uint64_t host[S_COUNT * 2] = {};
    e = cudaMemcpy(host, dout, sizeof(host), cudaMemcpyDeviceToHost);
    if (e != cudaSuccess) {
        fprintf(stderr, "cudaMemcpy: %s\n", cudaGetErrorString(e));
        return 1;
    }

    unsigned bad = 0;
    for (unsigned phase = 0; phase < 2; ++phase) {
        uint64_t expect[S_COUNT];
        expected_outputs(params[phase], expect);
        for (unsigned i = 0; i < S_COUNT; ++i) {
            uint64_t got = host[phase * S_COUNT + i];
            if (got != expect[i]) {
                if (bad < 8) {
                    fprintf(stderr,
                            "mismatch token=%u slot=%u got=%#llx expect=%#llx\n",
                            first_token + phase, i,
                            (unsigned long long)got,
                            (unsigned long long)expect[i]);
                }
                ++bad;
            }
        }
    }

    bool wrote = false;
    const bool wrote_ok = write_readback(host, first_token, &wrote);
    const char *readback = !wrote_ok ? "FAILED" :
                           wrote ? "written" : "skipped";
    printf("tokens=%u,%u fields=%u bad=%u readback=%s selfcheck=%s\n",
           first_token, first_token + 1, S_COUNT, bad,
           readback, bad ? "FAILED" : "OK");
    cudaFree(dout);
    return (bad || !wrote_ok) ? 1 : 0;
}
