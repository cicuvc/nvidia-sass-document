; The scalar fragment ABI is grouped again before register allocation.
declare { float, float, float, float } @llvm.nvvm.mma.m16n8k16.row.col.bf16(
    i32, i32, i32, i32, i32, i32, float, float, float, float)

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
  %A0 = extractelement <4 x i32> %A, i32 0
  %A1 = extractelement <4 x i32> %A, i32 1
  %A2 = extractelement <4 x i32> %A, i32 2
  %A3 = extractelement <4 x i32> %A, i32 3
  %B0 = extractelement <2 x i32> %B, i32 0
  %B1 = extractelement <2 x i32> %B, i32 1
  %C0 = extractelement <4 x float> %C, i32 0
  %C1 = extractelement <4 x float> %C, i32 1
  %C2 = extractelement <4 x float> %C, i32 2
  %C3 = extractelement <4 x float> %C, i32 3
  %ret = call { float, float, float, float } @llvm.nvvm.mma.m16n8k16.row.col.bf16(
      i32 %A0, i32 %A1, i32 %A2, i32 %A3, i32 %B0, i32 %B1,
      float %C0, float %C1, float %C2, float %C3)
  %d0 = extractvalue { float, float, float, float } %ret, 0
  %dst0 = insertelement <4 x float> poison, float %d0, i32 0
  %d1 = extractvalue { float, float, float, float } %ret, 1
  %dst1 = insertelement <4 x float> %dst0, float %d1, i32 1
  %d2 = extractvalue { float, float, float, float } %ret, 2
  %dst2 = insertelement <4 x float> %dst1, float %d2, i32 2
  %d3 = extractvalue { float, float, float, float } %ret, 3
  %D = insertelement <4 x float> %dst2, float %d3, i32 3
  store <4 x float> %D, ptr %dp, align 16
  ret void
}
