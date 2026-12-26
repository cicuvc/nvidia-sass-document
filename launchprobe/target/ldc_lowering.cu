// Compilation controls for tools/probe_ldc_cx.py. Disassemble only.
struct Block { unsigned words[128]; };
__constant__ Block table;

extern "C" __global__ void symbol_lane(unsigned *out) {
    unsigned i = threadIdx.x & 127;
    out[threadIdx.x] = table.words[i];
}
extern "C" __global__ void symbol_uniform(unsigned *out, unsigned index) {
    out[threadIdx.x] = table.words[index & 127];
}
extern "C" __global__ void param_lane(unsigned *out, const __grid_constant__ Block arg) {
    unsigned i = threadIdx.x & 127;
    out[threadIdx.x] = arg.words[i];
}
extern "C" __global__ void param_uniform(unsigned *out, const __grid_constant__ Block arg, unsigned index) {
    out[threadIdx.x] = arg.words[index & 127];
}
