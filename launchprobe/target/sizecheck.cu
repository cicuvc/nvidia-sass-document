// sizecheck.cu — ordinary-launch sweep of by-value kernel parameter sizes.
//
// Each kernel has exactly one byte-array parameter of the stated size.  Byte
// zero is the unique size tag and the rest has a deterministic fill; the
// parameter is consumed by an empty asm constraint so ptxas cannot discard
// the load.  There is intentionally no output parameter.
#include <cuda_runtime.h>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>

#define DEFINE_PROBE(N)                                  \
    struct Payload##N {                                  \
        uint8_t data[N];                                 \
    };                                                   \
    static_assert(sizeof(Payload##N) == N, "size");      \
    __global__ void probe_##N(Payload##N p)              \
    {                                                    \
        uint32_t first = p.data[0];                      \
        asm volatile("" : : "r"(first));                 \
    }

DEFINE_PROBE(1)
DEFINE_PROBE(4)
DEFINE_PROBE(8)
DEFINE_PROBE(12)
DEFINE_PROBE(15)
DEFINE_PROBE(16)
DEFINE_PROBE(17)
DEFINE_PROBE(20)
DEFINE_PROBE(24)
DEFINE_PROBE(31)
DEFINE_PROBE(32)
DEFINE_PROBE(33)
DEFINE_PROBE(40)
DEFINE_PROBE(48)
DEFINE_PROBE(56)
DEFINE_PROBE(63)
DEFINE_PROBE(64)

#define LAUNCH_PROBE(N)                                              \
    do {                                                             \
        Payload##N p;                                                \
        fill(p.data, N, token);                                      \
        probe_##N<<<1, 1>>>(p);                                      \
        e = cudaGetLastError();                                      \
        if (e != cudaSuccess) {                                      \
            fprintf(stderr, "probe_%d: %s\n", N,                     \
                    cudaGetErrorString(e));                          \
            return 1;                                                \
        }                                                            \
    } while (0)

static void fill(uint8_t *p, unsigned size, unsigned token)
{
    p[0] = (uint8_t)size;
    for (unsigned i = 1; i < size; ++i)
        p[i] = (uint8_t)((size + i * 17u + token * 3u) & 0xffu);
}

int main(int argc, char **argv)
{
    const unsigned salt = argc > 1 ? (unsigned)strtoul(argv[1], nullptr, 0) : 0;
    if (salt > 7) {
        fprintf(stderr, "salt must be in [0,7]\n");
        return 2;
    }

    cudaFree(0);
    cudaError_t e;
    const unsigned token = salt;
    LAUNCH_PROBE(1);
    LAUNCH_PROBE(4);
    LAUNCH_PROBE(8);
    LAUNCH_PROBE(12);
    LAUNCH_PROBE(15);
    LAUNCH_PROBE(16);
    LAUNCH_PROBE(17);
    LAUNCH_PROBE(20);
    LAUNCH_PROBE(24);
    LAUNCH_PROBE(31);
    LAUNCH_PROBE(32);
    LAUNCH_PROBE(33);
    LAUNCH_PROBE(40);
    LAUNCH_PROBE(48);
    LAUNCH_PROBE(56);
    LAUNCH_PROBE(63);
    LAUNCH_PROBE(64);

    e = cudaDeviceSynchronize();
    if (e != cudaSuccess) {
        fprintf(stderr, "sync: %s\n", cudaGetErrorString(e));
        return 1;
    }
    printf("salt=%u launched=17 sync=OK\n", salt);
    return 0;
}
