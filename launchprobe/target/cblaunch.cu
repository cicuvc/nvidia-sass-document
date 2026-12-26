// cblaunch.cu — from-scratch launch of a real nvcc-compiled cubin kernel
// (SASS extracted from target/demo_kernel.cubin at runtime).
//
// Default: reuse the reference launch's constant buffers (Phase 11).
// CB_VA_PAIR=1: bind two independent device allocations to CB0 in turn.
// Their VAs differ only at bit 38. Keep all other descriptors unchanged.
// CB_KERNEL=qmdconst: inject qmdconst_kernel.cubin, which reads c[0x3].
// CB0_CUSTOM=1 / CB3_CUSTOM=1: bind independent cudaMalloc buffers as QMD
// constant-buffer slot 0 / slot 3 (the two options may be combined).
#include <cuda.h>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <dlfcn.h>
#include <dirent.h>
#include <unistd.h>
#include <sys/mman.h>
#include <cuda_runtime.h>

#include "demo_kernel.cu"   // linked-in reference copy of `demo`
#include "demo2_kernel.cu"  // linked-in reference copy of `demo2`

#define QCONST_I0 0x11111111u
#define QCONST_I1 0x22222222u
#define QCONST_I2 0x33333333u
#define QCONST_I3 0x44444444u

// Local reference kernel: supplies a valid driver-built CB0 and a 16 B CB3
// descriptor. Injected code is extracted from target/qmdconst_kernel.cubin.
__constant__ uint32_t qmdconst_ref_const[4] = {
    QCONST_I0, QCONST_I1, QCONST_I2, QCONST_I3
};
__global__ void qmdconst_ref(int *out)
{
    out[threadIdx.x] = qmdconst_ref_const[threadIdx.x];
}

typedef void (*mark_fn)(const char *);
static mark_fn get_mark()
{
    static mark_fn fn = (mark_fn)dlsym(RTLD_DEFAULT, "nvtrace_mark");
    return fn;
}
#define MARK(msg) do { mark_fn f = get_mark(); if (f) f(msg); } while (0)

__global__ void warm() {}

struct Big { uint32_t a[64]; };
__global__ void dumpc(__grid_constant__ const Big b, int base_word, int count, uint32_t *out)
{
    #pragma unroll 1
    for (int i = 0; i < count; ++i)
        out[i] = b.a[base_word + i];
}

static void die(const char *what, cudaError_t e)
{
    fprintf(stderr, "[cblaunch] %s: %s\n", what, cudaGetErrorString(e));
    exit(1);
}
#define CK(x) do { cudaError_t e_ = (x); if (e_) die(#x, e_); } while (0)

static void check_driver(CUresult rc)
{
    if (rc == CUDA_SUCCESS) return;
    const char *why = nullptr;
    cuGetErrorString(rc, &why);
    fprintf(stderr, "[cblaunch] CUDA VMM: %d (%s)\n", rc, why ? why : "?");
    exit(1);
}

// Single-process probe. Only two mapping granules are backed by device memory.
// The sparse reservation and mappings live until the CUDA context exits.
static uint64_t make_pair(int *first, int *second)
{
    CUmemAllocationProp prop{};
    prop.type = CU_MEM_ALLOCATION_TYPE_PINNED;
    prop.location.type = CU_MEM_LOCATION_TYPE_DEVICE;
    CK(cudaGetDevice(&prop.location.id));
    size_t gran;
    check_driver(cuMemGetAllocationGranularity(&gran, &prop, CU_MEM_ALLOC_GRANULARITY_MINIMUM));
    constexpr uint64_t stride = 1ULL << 38;
    CUdeviceptr base;
    check_driver(cuMemAddressReserve(&base, 2 * stride + gran, 0, 0, 0));
    if (base & stride) base += stride;
    if (base >> 47) {
        fprintf(stderr, "VA outside tested 47-bit range\n");
        exit(1);
    }
    for (int i = 0; i < 2; ++i) {
        CUdeviceptr addr = base + i * stride;
        CUmemGenericAllocationHandle handle;
        check_driver(cuMemCreate(&handle, gran, &prop, 0));
        check_driver(cuMemMap(addr, gran, 0, handle, 0));
        check_driver(cuMemRelease(handle));
        CUmemAccessDesc access{};
        access.location = prop.location;
        access.flags = CU_MEM_ACCESS_FLAGS_PROT_READWRITE;
        check_driver(cuMemSetAccess(addr, gran, &access, 1));
        uint32_t bank[0x390 / 4]{};
        bank[0x37c / 4] = 0x00fffdc0;
        int *out = i ? second : first;
        memcpy(bank + 0x380 / 4, &out, sizeof(out));
        bank[0x388 / 4] = i ? 17 : 11;
        bank[0x38c / 4] = i ? 19 : 13;
        CK(cudaMemcpy((void *)addr, bank, sizeof(bank), cudaMemcpyHostToDevice));
    }
    CK(cudaDeviceSynchronize());
    return base;
}

int main()
{
    MARK("cblaunch start");
    CK(cudaFree(0));
    warm<<<1,1>>>();
    CK(cudaDeviceSynchronize());

    // learn driver QMD ring slot (c[0x0][0x148])
    uint32_t *cdump;
    CK(cudaMalloc(&cdump, 256 * 4));
    {
        Big dummy{};
        dumpc<<<1,1>>>(dummy, (0 - 0x380) / 4, 256, cdump);
        CK(cudaDeviceSynchronize());
    }
    uint32_t c0[256];
    CK(cudaMemcpy(c0, cdump, sizeof(c0), cudaMemcpyDeviceToHost));
    uint64_t stage_va = (((uint64_t)c0[0x14c / 4] << 32) | c0[0x148 / 4]) + 0x800;
    uint64_t qmd_sema_va = stage_va + 0x400;

    // reference launch: driver writes {d_out, pa, pb} into ITS const bank.
    // CB_KERNEL=demo2 switches to the second cubin (same param layout).
    int pa = 7, pb = 9;
    if (getenv("CB_A")) pa = atoi(getenv("CB_A"));
    if (getenv("CB_B")) pb = atoi(getenv("CB_B"));
    const char *kname = getenv("CB_KERNEL") ? getenv("CB_KERNEL") : "demo";
    int is_demo2 = strcmp(kname, "demo2") == 0;
    int is_qmdconst = strcmp(kname, "qmdconst") == 0;
    const char *cubin_path = is_qmdconst ? "target/qmdconst_kernel.cubin" :
                             is_demo2 ? "target/demo2_kernel.cubin" :
                                        "target/demo_kernel.cubin";
    int *d_ref, *d_out;
    CK(cudaMalloc(&d_ref, 16));
    CK(cudaMalloc(&d_out, 256));
    CK(cudaMemset(d_ref, 0, 16));
    CK(cudaMemset(d_out, 0, 256));
    if (is_qmdconst) qmdconst_ref<<<1,4>>>(d_out);
    else if (is_demo2) demo2<<<1,4>>>(d_out, pa, pb);
    else          demo <<<1,4>>>(d_out, pa, pb);
    CK(cudaDeviceSynchronize());
    MARK("reference done");
    CK(cudaMemset(d_out, 0, 256));
    CK(cudaDeviceSynchronize());

    // extract SASS from the cubin file (CB_CODE env overrides for bisection)
    const char *code_path = getenv("CB_CODE");
    if (!code_path) {
        char cmd[512];
        snprintf(cmd, sizeof cmd, "python3 tools/extract_cubin.py %s %s /tmp/cblaunch_code.bin",
                 cubin_path, kname);
        if (system(cmd) != 0) {
            fprintf(stderr, "[cblaunch] extract failed\n");
            return 1;
        }
        code_path = "/tmp/cblaunch_code.bin";
    }
    int regcount = 16;
    {
        char meta_path[600];
        snprintf(meta_path, sizeof(meta_path), "%s.meta", code_path);
        FILE *mf = fopen(meta_path, "r");
        int meta_reg = 0;
        if (mf) {
            char line[128];
            while (fgets(line, sizeof(line), mf))
                if (sscanf(line, "regcount=%d", &meta_reg) == 1 && meta_reg)
                    if (meta_reg > regcount) regcount = meta_reg;
            fclose(mf);
        }
    }
    const char *reg_env = getenv("CB_REGCOUNT");
    if (reg_env) regcount = atoi(reg_env);

    // capture the driver's const-bank descriptors from its launch segment
    uint64_t cb_va = 0;
    uint32_t desc[8] = {};   // +0xa8,+0xac,+0xb0,+0xb4,+0xd0,+0xd4,+0xe0,+0xe4
    uint32_t desc3[2] = {};  // +0xc0,+0xc4
    {
        const char *dd = getenv("NVTRACE_DUMP_DIR");
        char best[512] = "";
        DIR *dp = opendir(dd ? dd : ".");
        struct dirent *de;
        while (dp && (de = readdir(dp))) {
            if (strncmp(de->d_name, "nvtrace-seg-", 12) == 0 &&
                strcmp(de->d_name, best) > 0) {
                char p[600]; snprintf(p, sizeof(p), "%s/%s", dd, de->d_name);
                FILE *f = fopen(p, "rb");
                if (!f) continue;
                fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
                uint8_t *buf = (uint8_t *)malloc(sz);
                if (fread(buf, 1, sz, f) != (size_t)sz) { fclose(f); free(buf); continue; }
                fclose(f);
                uint64_t seg_bank_va = 0;
                uint32_t seg_desc[8] = {};
                uint32_t seg_desc3[2] = {};
                for (long o = 0; o + 400 <= sz; o += 4) {
                    uint32_t w, fl, st;
                    memcpy(&w, buf + o, 4);
                    memcpy(&fl, buf + o + 4, 4);
                    memcpy(&st, buf + o + 8, 4);
                    if (w == 0x206220c6 && fl == 0x40000000 && (st >> 24) == 0x02) {
                        uint32_t qa8; memcpy(&qa8, buf + o + 12 + 0xa8, 4);
                        if (qa8) {
                            static const int offs[8] = {0xa8,0xac,0xb0,0xb4,0xd0,0xd4,0xe0,0xe4};
                            for (int k = 0; k < 8; k++)
                                memcpy(&seg_desc[k], buf + o + 12 + offs[k], 4);
                            memcpy(&seg_desc3[0], buf + o + 12 + 0xc0, 4);
                            memcpy(&seg_desc3[1], buf + o + 12 + 0xc4, 4);
                            seg_bank_va = ((uint64_t)(seg_desc[1] & 0x1ff) << 38) |
                                          ((uint64_t)qa8 << 6);
                        }
                    }
                }
                if (seg_bank_va) {
                    cb_va = seg_bank_va;
                    memcpy(desc, seg_desc, sizeof(desc));
                    memcpy(desc3, seg_desc3, sizeof(desc3));
                    strncpy(best, de->d_name, sizeof(best) - 1);
                }
                free(buf);
            }
        }
        if (dp) closedir(dp);
        if (!cb_va) { fprintf(stderr, "[cblaunch] no driver QMD found\n"); return 1; }
        fprintf(stderr, "[cblaunch] driver bank VA %#lx (from %s)\n", cb_va, best);
    }

    const bool custom_cb3 = is_qmdconst && getenv("CB3_CUSTOM") != nullptr;
    const bool custom_cb0 = is_qmdconst && getenv("CB0_CUSTOM") != nullptr;
    uint32_t custom_words[4] = {
        0xcafebabeu, 0x12345678u, 0xa5a55a5au, 0xdeadbeefu
    };
    uint32_t *d_custom = nullptr;
    uint32_t *d_cb0 = nullptr;
    if (custom_cb3) {
        CK(cudaMalloc(&d_custom, 0x100));
        CK(cudaMemcpy(d_custom, custom_words, sizeof(custom_words),
                      cudaMemcpyHostToDevice));
    }
    if (custom_cb0) {
        uint32_t bank[0x390 / 4] = {};
        bank[0x37c / 4] = 0x00fffdc0u;
        uint64_t out_va = (uint64_t)d_ref;
        memcpy(&bank[0x380 / 4], &out_va, sizeof(out_va));
        CK(cudaMalloc(&d_cb0, sizeof(bank)));
        CK(cudaMemcpy(d_cb0, bank, sizeof(bank), cudaMemcpyHostToDevice));
    }
    if (is_qmdconst && !custom_cb3 && (!desc3[0] || !desc3[1])) {
        fprintf(stderr, "[cblaunch] no driver CB3 descriptor found\n");
        return 1;
    }

    const bool pair = getenv("CB_VA_PAIR") != nullptr;
    if (pair && custom_cb0) {
        fprintf(stderr, "[cblaunch] CB_VA_PAIR and CB0_CUSTOM are exclusive\n");
        return 1;
    }
    if (pair) {
        cb_va = make_pair(d_ref, d_out);
        desc[0] = (uint32_t)(cb_va >> 6);
        // Preserve all bits outside the experimentally observed VA[46:38].
        desc[1] = (desc[1] & ~0x1ffu) | (uint32_t)(cb_va >> 38);
    }

    // pinned arena: kernel code + report sema (full-width VA fields).
    uint8_t *arena;
    CK(cudaHostAlloc((void **)&arena, 1 << 20, cudaHostAllocDefault));
    memset(arena, 0, 1 << 20);
    uint64_t code_va = (uint64_t)arena + 0x1000;
    volatile uint32_t *rep_sema = (volatile uint32_t *)(arena + 0x2000);
    uint64_t rep_sema_va = (uint64_t)arena + 0x2000;

    FILE *kf = fopen(code_path, "rb");
    if (!kf) { perror("code bin"); return 1; }
    size_t klen = fread(arena + 0x1000, 1, 0x1000, kf);
    fclose(kf);
    fprintf(stderr, "[cblaunch] SASS %zu bytes, regcount=%d, staging %#lx\n",
            klen, regcount, stage_va);
    fprintf(stderr, "[cblaunch] VAs: cb=%#lx out=%#lx rep_sema=%#lx qmd_sema=%#lx\n",
            cb_va, (uint64_t)d_out, rep_sema_va, qmd_sema_va);

    // QMD — reuse driver's bank descriptors.
    uint32_t q[96] = {};
    q[0x10/4] = 0x013f0000;
    uint64_t spacer_va = stage_va + 0x1800;       // inert next-QMD (3 slots out)
    int link_mode = getenv("CB_NOLINK") ? 0 : (getenv("CB_SELFLINK") ? 1 : 2);
    if (link_mode == 0)      q[0x30/4] = 0;
    else if (link_mode == 1) q[0x30/4] = (uint32_t)(stage_va >> 8);
    else                     q[0x30/4] = (uint32_t)(spacer_va >> 8);
    q[0x3c/4] = (uint32_t)qmd_sema_va;
    q[0x40/4] = 2;
    q[0x50/4] = 1;
    q[0x80/4] = (uint32_t)(code_va >> 4);
    // +0x84hi = register/local allocation sizing: 0x100 + 4*regcount for
    // STACK=0 kernels (driver: reg8->0x120, reg16->0x140). Under-sizing it
    // silently clamps the usable register window (R8+ faults).
    uint32_t alloc84 = 0x100u + 4u * (uint32_t)regcount;
    q[0x84/4] = (alloc84 << 16) | (uint32_t)((code_va >> 36) & 0xffff);
    q[0x88/4] = 4 | (1u << 16);                       // blockDim (4,1,_)
    q[0x8c/4] = 1 | ((uint32_t)regcount << 8) | (2u << 16);  // blockDim.z=1, regcount, alloc mode=2
    q[0x9c/4] = 1; q[0xa0/4] = 1; q[0xa4/4] = 1;
    q[0xa8/4] = desc[0]; q[0xac/4] = desc[1];
    if (custom_cb0) {
        uint64_t va = (uint64_t)d_cb0;
        const uint32_t size = 0x390;
        q[0xa8/4] = (uint32_t)(va >> 6);
        q[0xac/4] = ((uint32_t)(va >> 38) & 0x7ffffu) |
                    ((size >> 4) << 19);
        fprintf(stderr, "[cblaunch] custom CB0 VA=%#lx desc=%08x/%08x\n",
                (unsigned long)va, q[0xa8/4], q[0xac/4]);
    }
    q[0xb0/4] = desc[2]; q[0xb4/4] = desc[3];
    q[0xd0/4] = desc[4]; q[0xd4/4] = desc[5];
    q[0xe0/4] = desc[6]; q[0xe4/4] = desc[7];
    q[0xe8/4] = 1;
    if (is_qmdconst) {
        q[0xe8/4] |= 1u << 12;          // constant-buffer slot 3 valid
        if (custom_cb3) {
            uint64_t va = (uint64_t)d_custom;
            const uint32_t size = 16;
            q[0xc0/4] = (uint32_t)(va >> 6);
            q[0xc4/4] = ((uint32_t)(va >> 38) & 0x7ffffu) |
                        ((size >> 4) << 19);
            fprintf(stderr, "[cblaunch] custom CB3 VA=%#lx desc=%08x/%08x\n",
                    (unsigned long)va, q[0xc0/4], q[0xc4/4]);
        } else {
            q[0xc0/4] = desc3[0];
            q[0xc4/4] = desc3[1];
            fprintf(stderr, "[cblaunch] driver CB3 desc=%08x/%08x\n",
                    q[0xc0/4], q[0xc4/4]);
        }
    }
    q[0xec/4] = (uint32_t)(code_va >> 8);
    q[0xf0/4] = (uint32_t)(code_va >> 40);

    uint32_t seg[256 * 5 + 3 + 98 + 1 + 98 + 1 + 4];
    int n = 0;
    // probe sema A: fires iff the channel survived up to the QMD record
    volatile uint32_t *sema_a = rep_sema + 4;
    uint64_t sema_a_va = rep_sema_va + 16;
    seg[n++] = 0x200426c0;
    seg[n++] = (uint32_t)(sema_a_va >> 32);
    seg[n++] = (uint32_t)(sema_a_va & 0xffffffff);
    seg[n++] = 0xaaaa0001;
    seg[n++] = 0x04;
    if (link_mode == 2) {
        // inert spacer QMD, staged at spacer_va, chain ends (+0x30=0)
        uint32_t sp[96] = {};
        sp[0x10/4] = 0x00800002;
        sp[0x28/4] = 0x00230000;
        sp[0x38/4] = 0x00500200;
        seg[n++] = 0x206220c6;
        seg[n++] = 0x40000000;
        seg[n++] = (uint32_t)(spacer_va >> 8);
        memcpy(&seg[n], sp, 384); n += 96;
    }
    seg[n++] = 0x206220c6;
    seg[n++] = 0x40000000;
    seg[n++] = (uint32_t)(stage_va >> 8);
    const int qstart = n;
    memcpy(&seg[n], q, 384); n += 96;
    seg[n++] = 0x200426c0;
    seg[n++] = (uint32_t)(rep_sema_va >> 32);
    seg[n++] = (uint32_t)(rep_sema_va & 0xffffffff);
    seg[n++] = 0xdead0002;
    seg[n++] = 0x04;
    const char *dir = getenv("NVTRACE_DUMP_DIR");
    if (!dir) return 1;
    for (int i = 0; i < (pair ? 2 : 1); ++i) {
        if (i) seg[qstart + 0xac/4] ^= 1;
        fprintf(stderr, "[cblaunch] CB0 lo=%08x hi=%08x\n",
                seg[qstart + 0xa8/4], seg[qstart + 0xac/4]);
        *sema_a = *rep_sema = 0;
        __sync_synchronize();
        char cmd[1024];
        if (snprintf(cmd, sizeof(cmd), "injectraw:%s/cblaunch-%d.bin", dir, i) >= (int)sizeof(cmd))
            return 1;
        FILE *sf = fopen(cmd + strlen("injectraw:"), "wb");
        if (!sf || fwrite(seg, 4, n, sf) != (size_t)n || fclose(sf)) {
            perror("write segment");
            return 1;
        }
        MARK(cmd);
        for (int j = 0; j < 2000 && *rep_sema != 0xdead0002u; ++j)
            usleep(1000);
        fprintf(stderr, "[cblaunch] sema = %#x semaA = %#x\n", *rep_sema, *sema_a);
        if (*rep_sema != 0xdead0002u) return 1;
    }
    int href[4] = {}, hout[64] = {};
    int hdriver[4] = {};
    void *result_ptr = custom_cb0 ? (void *)d_ref : (void *)d_out;
    cudaError_t e1 = cudaMemcpy(hout, result_ptr,
                                custom_cb0 ? 16 : 256,
                                cudaMemcpyDeviceToHost);
    cudaError_t ezero = custom_cb0
        ? cudaMemcpy(hdriver, d_out, sizeof(hdriver), cudaMemcpyDeviceToHost)
        : cudaSuccess;
    if (custom_cb0)
        fprintf(stderr, "[cblaunch] driver-CB0 output = %08x %08x %08x %08x\n",
                (unsigned)hdriver[0], (unsigned)hdriver[1],
                (unsigned)hdriver[2], (unsigned)hdriver[3]);
    fprintf(stderr, "[cblaunch] out = %d %d %d %d (memcpy %s)\n",
            hout[0], hout[1], hout[2], hout[3], e1 ? cudaGetErrorString(e1) : "ok");
    if (!e1)
        fprintf(stderr, "[cblaunch]   ptr=%08x_%08x a=%d b=%d tid=%d stk=%08x wide=%08x_%08x\n",
                hout[1], hout[0], hout[2], hout[3], hout[4], hout[5], hout[7], hout[6]);
    cudaError_t e2 = cudaMemcpy(href, d_ref, 16, cudaMemcpyDeviceToHost);
    fprintf(stderr, "[cblaunch] ref = %d %d %d %d (memcpy %s)\n",
            href[0], href[1], href[2], href[3], e2 ? cudaGetErrorString(e2) : "ok");
    cudaError_t e3 = cudaDeviceSynchronize();
    if (e3) fprintf(stderr, "[cblaunch] sync err: %s\n", cudaGetErrorString(e3));
    int good = !e1 && !e3 && !ezero;
    if (is_qmdconst) {
        const uint32_t qwant[4] = {
            QCONST_I0, QCONST_I1, QCONST_I2, QCONST_I3
        };
        const uint32_t *want = custom_cb3 ? custom_words : qwant;
        for (int i = 0; i < 4; i++)
            good &= (uint32_t)hout[i] == want[i];
        if (custom_cb0)
            for (int i = 0; i < 4; i++)
                good &= hdriver[i] == 0;
    } else {
        good &= !e2;
        for (int i = 0; i < 4; i++)
        {
            int delta = is_demo2 ? -i : i;
            good &= hout[i] == (pair ? 17 * 19 : pa * pb) + delta;
            if (pair) good &= href[i] == 11 * 13 + delta;
        }
    }
    fprintf(stderr, "[cblaunch] kernel=%s %s\n", kname, good ? "SUCCESS" : "FAIL");
    return good ? 0 : 1;
}
