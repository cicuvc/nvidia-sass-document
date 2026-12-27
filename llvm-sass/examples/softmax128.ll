; Each warp computes one row of 128 finite FP32 logits.
; Launch a 1-D grid of rows / (blockDim.x / 32) full CTAs. Use 16-byte
; aligned arrays. Exponentiation and reciprocal allow approximate math.
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare float @llvm.vector.reduce.fmax.v4f32(<4 x float>)
declare float @llvm.maxnum.f32(float, float)
declare float @llvm.nvvm.shfl.sync.bfly.f32(i32, float, i32, i32)
declare <4 x float> @llvm.exp.v4f32(<4 x float>)
declare float @llvm.vector.reduce.fadd.v4f32(float, <4 x float>)
declare float @llvm.nvvm.rcp.approx.ftz.f(float)

define void @softmax128(ptr %out, ptr %in) denormal_fpenv(float: preservesign) {
  %thread = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %block = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %size = call i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
  %base = mul i32 %block, %size
  %i = add i32 %base, %thread
  %index = zext i32 %i to i64
  %src = getelementptr <4 x float>, ptr %in, i64 %index
  %dst = getelementptr <4 x float>, ptr %out, i64 %index
  %x = load <4 x float>, ptr %src, align 16

  %m0 = call float @llvm.vector.reduce.fmax.v4f32(<4 x float> %x)
  %n1 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %m0, i32 1, i32 31)
  %m1 = call float @llvm.maxnum.f32(float %m0, float %n1)
  %n2 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %m1, i32 2, i32 31)
  %m2 = call float @llvm.maxnum.f32(float %m1, float %n2)
  %n4 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %m2, i32 4, i32 31)
  %m4 = call float @llvm.maxnum.f32(float %m2, float %n4)
  %n8 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %m4, i32 8, i32 31)
  %m8 = call float @llvm.maxnum.f32(float %m4, float %n8)
  %n16 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %m8, i32 16, i32 31)
  %m16 = call float @llvm.maxnum.f32(float %m8, float %n16)

  %m = insertelement <4 x float> poison, float %m16, i32 0
  %max = shufflevector <4 x float> %m, <4 x float> poison, <4 x i32> zeroinitializer
  %centered = fsub <4 x float> %x, %max
  %e = call afn <4 x float> @llvm.exp.v4f32(<4 x float> %centered)
  %s0 = call reassoc float @llvm.vector.reduce.fadd.v4f32(float 0.0, <4 x float> %e)
  %y1 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %s0, i32 1, i32 31)
  %s1 = fadd float %s0, %y1
  %y2 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %s1, i32 2, i32 31)
  %s2 = fadd float %s1, %y2
  %y4 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %s2, i32 4, i32 31)
  %s4 = fadd float %s2, %y4
  %y8 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %s4, i32 8, i32 31)
  %s8 = fadd float %s4, %y8
  %y16 = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %s8, i32 16, i32 31)
  %s16 = fadd float %s8, %y16

  %inv = call float @llvm.nvvm.rcp.approx.ftz.f(float %s16)
  %r = insertelement <4 x float> poison, float %inv, i32 0
  %scale = shufflevector <4 x float> %r, <4 x float> poison, <4 x i32> zeroinitializer
  %result = fmul <4 x float> %e, %scale
  store <4 x float> %result, ptr %dst, align 16
  ret void
}
