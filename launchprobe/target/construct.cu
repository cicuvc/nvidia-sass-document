// construct.c — from-scratch launch: build custom CB0/CB3 + code + QMD +
// segment in userspace (no replayed launch template), submit via injectraw
// and verify both constant buffers.
//
// Layout in one pinned arena (cudaHostAlloc, UVM => CPU VA == GPU VA):
//   +0x1000  kernel code (SASS, from tools/gen_construct_kernel.py)
//   +0x2000  report semaphore (u32, polled from CPU)
// Device memory: custom CB0, custom CB3, QMD staging, kernel out buffer.
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <dlfcn.h>
#include <unistd.h>
#include <cuda_runtime.h>

typedef void (*mark_fn)(const char *);
static mark_fn get_mark()
{
    static mark_fn fn = (mark_fn)dlsym(RTLD_DEFAULT, "nvtrace_mark");
    return fn;
}
#define MARK(msg) do { mark_fn f = get_mark(); if (f) f(msg); } while (0)

__global__ void warm() {}

struct Big { uint32_t a[64]; };
// reads c[0x0][i*4] into out[i] (negative dynamic index below param base 0x380)
__global__ void dumpc(__grid_constant__ const Big b, int base_word, int count, uint32_t *out)
{
    #pragma unroll 1
    for (int i = 0; i < count; ++i)
        out[i] = b.a[base_word + i];
}

static void die(const char *what, cudaError_t e)
{
    fprintf(stderr, "[construct] %s: %s\n", what, cudaGetErrorString(e));
    exit(1);
}
#define CK(x) do { cudaError_t e_ = (x); if (e_) die(#x, e_); } while (0)

int main()
{
    MARK("construct start");
    CK(cudaFree(0));
    warm<<<1,1>>>();
    CK(cudaDeviceSynchronize());
    MARK("warmup done");

    // Warm-up 2: dump c[0x0] to learn the driver's low QMD ring slot
    // (c[0x0][0x148]); the inline-QMD staging target is encoded as VA>>8.
    // Constant-buffer descriptors are separate and carry the full 57-bit VA.
    uint32_t *cdump;
    CK(cudaMalloc(&cdump, 256 * 4));
    {
        Big dummy{};
        dummy.a[0] = 0xDEADBEEF;
        dumpc<<<1,1>>>(dummy, (0 - 0x380) / 4, 256, cdump);
        CK(cudaDeviceSynchronize());
    }
    uint32_t c0[256];
    CK(cudaMemcpy(c0, cdump, sizeof(c0), cudaMemcpyDeviceToHost));
    uint64_t qmd_ring_slot = ((uint64_t)c0[0x14c / 4] << 32) | c0[0x148 / 4];
    uint64_t stage_va = qmd_ring_slot + 0x800;   // next slot (driver advances +0x800/launch)
    uint64_t qmd_sema_va = stage_va + 0x400;     // unused tail of our staging slot
    fprintf(stderr, "[construct] qmd ring slot=%#lx -> staging at %#lx\n",
            qmd_ring_slot, stage_va);

    // --- allocations ---
    uint8_t *arena;
    CK(cudaHostAlloc((void **)&arena, 1 << 20, cudaHostAllocDefault));
    memset(arena, 0, 1 << 20);
    uint64_t code_va = (uint64_t)arena + 0x1000;
    volatile uint32_t *rep_sema = (volatile uint32_t *)(arena + 0x2000);
    uint64_t rep_sema_va = (uint64_t)arena + 0x2000;

    void *out;
    CK(cudaMalloc(&out, 0x100));
    CK(cudaMemset(out, 0, 0x100));
    uint64_t out_va = (uint64_t)out;

    uint32_t *cb0 = nullptr;
    uint32_t *cb3 = nullptr;
    uint32_t bank[0x390 / 4] = {};
    bank[0x37c / 4] = 0x00fffdc0u;
    memcpy(&bank[0x380 / 4], &out_va, sizeof(out_va));
    uint32_t const_words[4] = {
        0xcafebabeu, 0x12345678u, 0xa5a55a5au, 0xdeadbeefu
    };
    CK(cudaMalloc(&cb0, sizeof(bank)));
    CK(cudaMemcpy(cb0, bank, sizeof(bank), cudaMemcpyHostToDevice));
    CK(cudaMalloc(&cb3, sizeof(const_words)));
    CK(cudaMemcpy(cb3, const_words, sizeof(const_words), cudaMemcpyHostToDevice));
    uint64_t cb0_va = (uint64_t)cb0;
    uint64_t cb3_va = (uint64_t)cb3;
    fprintf(stderr,
            "[construct] arena=%#lx out=%#lx cb0=%#lx cb3=%#lx\n",
            (uint64_t)arena, out_va, cb0_va, cb3_va);

    // --- kernel code via repo assembler ---
    char cmd[512];
    snprintf(cmd, sizeof cmd,
             "python3 tools/gen_construct_kernel.py > /tmp/construct_kernel.bin");
    if (system(cmd) != 0) { fprintf(stderr, "[construct] gen failed\n"); return 1; }
    FILE *kf = fopen("/tmp/construct_kernel.bin", "rb");
    if (!kf) { perror("kernel bin"); return 1; }
    size_t klen = fread(arena + 0x1000, 1, 0x1000, kf);
    fclose(kf);
    fprintf(stderr, "[construct] kernel %zu bytes at %#lx\n", klen, code_va);

    // --- QMD (384B) ---
    uint32_t q[96] = {};
    q[0x10/4] = 0x013f0000;
    q[0x30/4] = (uint32_t)((stage_va + 0x1800) >> 8);
    q[0x3c/4] = (uint32_t)qmd_sema_va;
    q[0x40/4] = 2;
    q[0x50/4] = 1;
    q[0x80/4] = (uint32_t)(code_va >> 4);
    q[0x84/4] = ((0x100u + 4u * 16u) << 16) |
                (uint32_t)((code_va >> 36) & 0xffff);
    q[0x88/4] = 1 | (1u << 16);
    q[0x8c/4] = 1 | (16u << 8) | (2u << 16);
    q[0x9c/4] = 1; q[0xa0/4] = 1; q[0xa4/4] = 1;  // gridDim
    q[0xa8/4] = (uint32_t)(cb0_va >> 6);
    q[0xac/4] = ((uint32_t)(cb0_va >> 38) & 0x7ffffu) |
                ((0x390u >> 4) << 19);
    q[0xc0/4] = (uint32_t)(cb3_va >> 6);
    q[0xc4/4] = ((uint32_t)(cb3_va >> 38) & 0x7ffffu) |
                ((16u >> 4) << 19);
    q[0xe8/4] = 1u | (1u << 12);                 // CB0 + CB3 valid
    q[0xec/4] = (uint32_t)(code_va >> 8);
    q[0xf0/4] = (uint32_t)(code_va >> 40);

    // --- segment: probe, spacer QMD, our QMD, report semaphore ---
    uint32_t seg[5 + 3 + 96 + 3 + 96 + 5];
    int n = 0;
    uint64_t sema_a_va = rep_sema_va + 16;
    seg[n++] = 0x200426c0;
    seg[n++] = (uint32_t)(sema_a_va >> 32);
    seg[n++] = (uint32_t)(sema_a_va & 0xffffffff);
    seg[n++] = 0xaaaa0001;
    seg[n++] = 0x04;
    uint32_t sp[96] = {};
    sp[0x10/4] = 0x00800002;
    sp[0x28/4] = 0x00230000;
    sp[0x38/4] = 0x00500200;
    uint64_t spacer_va = stage_va + 0x1800;
    seg[n++] = 0x206220c6;
    seg[n++] = 0x40000000;
    seg[n++] = (uint32_t)(spacer_va >> 8);
    memcpy(&seg[n], sp, 384); n += 96;
    seg[n++] = 0x206220c6;
    seg[n++] = 0x40000000;
    seg[n++] = (uint32_t)(stage_va >> 8);
    memcpy(&seg[n], q, 384); n += 96;
    seg[n++] = 0x200426c0;
    seg[n++] = (uint32_t)(rep_sema_va >> 32);
    seg[n++] = (uint32_t)(rep_sema_va & 0xffffffff);
    seg[n++] = 0xdead0001;
    seg[n++] = 0x04;
    FILE *sf = fopen("/tmp/rawseg.bin", "wb");
    fwrite(seg, 4, n, sf);
    fclose(sf);
    fprintf(stderr, "[construct] segment %d dwords written\n", n);

    // --- inject ---
    MARK("injectraw:/tmp/rawseg.bin");

    // --- poll report semaphore ---
    int ok = 0;
    for (int i = 0; i < 2000; i++) {
        if (*rep_sema == 0xdead0001u) { ok = 1; break; }
        usleep(1000);
    }
    fprintf(stderr, "[construct] report sema = %#x (%s)\n", *rep_sema,
            ok ? "SIGNALED" : "TIMEOUT");

    uint32_t h[4] = {};
    cudaError_t e = cudaMemcpy(h, out, 16, cudaMemcpyDeviceToHost);
    fprintf(stderr, "[construct] out = %08x %08x %08x %08x (memcpy %s)\n",
            h[0], h[1], h[2], h[3], e ? cudaGetErrorString(e) : "ok");
    e = cudaDeviceSynchronize();
    if (e) fprintf(stderr, "[construct] post sync err: %s\n", cudaGetErrorString(e));
    int good = ok && !e;
    for (int i = 0; i < 4; ++i)
        good &= h[i] == const_words[i];
    fprintf(stderr, "[construct] %s\n", good ? "SUCCESS" : "FAIL");
    return good ? 0 : 1;
}
