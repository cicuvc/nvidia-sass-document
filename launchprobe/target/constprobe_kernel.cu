// constprobe_kernel.cu — small sm_120 cubin with user constant and kernel
// parameters read in the same launch.
#include <cstdint>

extern "C" __constant__ uint32_t user_const[4] = {
    0x11111111u, 0x22222222u, 0x33333333u, 0x44444444u
};

extern "C" __global__ void const_probe(uint64_t *out,
                                       uint64_t param64,
                                       uint32_t param32)
{
    out[0] = param32;
    out[1] = param64;
    out[2] = user_const[0];
    out[3] = user_const[1];
    out[4] = user_const[2];
    out[5] = user_const[3];
}
