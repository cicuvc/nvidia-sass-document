; Per-lane fragments of m16n8k16 matrix tiles. Use complete warps.
; A = four packed pairs of bf16, B = two packed pairs, C and D = four floats.
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
define void @mma(ptr %out, ptr %a, ptr %b, ptr %c) {
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %i = zext i32 %t to i64
  %ap = getelementptr <4 x i32>, ptr %a, i64 %i
  %bp = getelementptr <2 x i32>, ptr %b, i64 %i
  %cp = getelementptr <4 x float>, ptr %c, i64 %i
  %dp = getelementptr <4 x float>, ptr %out, i64 %i
  %A = load <4 x i32>, ptr %ap, align 16
  %B = load <2 x i32>, ptr %bp, align 8
  %C = load <4 x float>, ptr %cp, align 16
  %D = call <4 x float> asm sideeffect "HMMA.16816.F32.BF16 $0, $1, $2, $3;", "=q,q,l,q"(<4 x i32> %A, <2 x i32> %B, <4 x float> %C)
  store <4 x float> %D, ptr %dp, align 16
  ret void
}
