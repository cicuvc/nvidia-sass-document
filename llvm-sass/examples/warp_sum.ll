; One warp per 32 values, with the result returned to every member.
; Launch a one-dimensional block with a multiple of 32 threads.
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare float @llvm.nvvm.shfl.sync.bfly.f32(i32, float, i32, i32)

define void @warp_sum(ptr %dst, ptr %src) {
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %i = zext i32 %t to i64
  %p = getelementptr float, ptr %src, i64 %i
  %x = load float, ptr %p, align 4
  %s1 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %x, i32 1, i32 31)
  %x1 = fadd float %x, %s1
  %s2 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %x1, i32 2, i32 31)
  %x2 = fadd float %x1, %s2
  %s4 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %x2, i32 4, i32 31)
  %x4 = fadd float %x2, %s4
  %s8 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %x4, i32 8, i32 31)
  %x8 = fadd float %x4, %s8
  %s16 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %x8, i32 16, i32 31)
  %r = fadd float %x8, %s16
  %q = getelementptr float, ptr %dst, i64 %i
  store float %r, ptr %q, align 4
  ret void
}
