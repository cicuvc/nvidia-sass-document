// qmdconst_kernel.cu — QMD-injected kernel that reads constant bank 3.
#include <cstdint>

#define QCONST_I0 0x11111111u
#define QCONST_I1 0x22222222u
#define QCONST_I2 0x33333333u
#define QCONST_I3 0x44444444u

extern "C" __constant__ uint32_t qconst[4] = {
    QCONST_I0, QCONST_I1, QCONST_I2, QCONST_I3
};

extern "C" __global__ void qmdconst(int *out)
{
    out[threadIdx.x] = qconst[threadIdx.x];
}
