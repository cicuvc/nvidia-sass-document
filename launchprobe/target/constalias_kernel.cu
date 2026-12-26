// constalias_kernel.cu — probe global-path access to __constant__ storage.
#include <cstdint>

extern "C" __constant__ uint32_t alias_const[4] = {
    0x11111111u, 0x22222222u, 0x33333333u, 0x44444444u
};

extern "C" __global__ void ldg_probe(const uint32_t *p, uint64_t *out)
{
    uint32_t v0, v1, v2, v3;
    asm volatile("ld.global.u32 %0, [%1];" : "=r"(v0) : "l"(p));
    asm volatile("ld.global.u32 %0, [%1];" : "=r"(v1) : "l"(p + 1));
    asm volatile("ld.global.u32 %0, [%1];" : "=r"(v2) : "l"(p + 2));
    asm volatile("ld.global.u32 %0, [%1];" : "=r"(v3) : "l"(p + 3));
    out[0] = v0;
    out[1] = v1;
    out[2] = v2;
    out[3] = v3;
    // Also materialize the compiler's normal c[0x3] path so one launch can
    // compare LDCU and explicit ld.global views of the same symbol.
    out[4] = alias_const[0];
    out[5] = alias_const[1];
    out[6] = alias_const[2];
    out[7] = alias_const[3];
}
