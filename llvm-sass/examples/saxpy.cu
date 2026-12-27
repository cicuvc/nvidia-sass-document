// Use Clang's device frontend with -emit-llvm. No CUDA headers are needed.
// The assembly string in saxpy_inline uses the repository's SASS dialect.
extern "C" __attribute__((global)) void
saxpy(float *out, const float *x, const float *y, unsigned n, float scale) {
  unsigned i = __nvvm_read_ptx_sreg_ctaid_x() * __nvvm_read_ptx_sreg_ntid_x() +
               __nvvm_read_ptx_sreg_tid_x();
  if (i < n)
    out[i] = scale * x[i] + y[i];
}

extern "C" __attribute__((global)) void
saxpy_inline(float *out, const float *x, const float *y, unsigned n, float scale) {
  unsigned i = __nvvm_read_ptx_sreg_ctaid_x() * __nvvm_read_ptx_sreg_ntid_x() +
               __nvvm_read_ptx_sreg_tid_x();
  if (i < n) {
    float value;
    asm volatile("FFMA %0, %1, %2, %3;" : "=f"(value)
                 : "f"(scale), "f"(x[i]), "f"(y[i]));
    out[i] = value;
  }
}
