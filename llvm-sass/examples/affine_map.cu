// Clang emits device LLVM IR only. The template is sm_120 SASS.
static __attribute__((device)) unsigned affine(unsigned x, unsigned scale, unsigned bias) {
    unsigned vals[2] = { x, bias };
    unsigned result;
    asm("IMAD %0, %1, %2, %3;" : "=r"(result)
        : "r"(vals[0]), "r"(scale), "r"(vals[1]));
    return result;
}

extern "C" __attribute__((global)) void affine_map(
    unsigned* out, const unsigned* src, unsigned n,
    unsigned scale, unsigned bias) {
    unsigned i = __nvvm_read_ptx_sreg_ctaid_x() * __nvvm_read_ptx_sreg_ntid_x()
               + __nvvm_read_ptx_sreg_tid_x();
    if (i < n) out[i] = affine(src[i], scale, bias);
}
