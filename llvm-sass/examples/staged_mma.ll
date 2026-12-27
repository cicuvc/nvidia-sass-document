; One 32-thread CTA per row-major D[16][8] = A[16][16] * B[16][8].
; A and B contain BF16 values. D is FP32. Consecutive CTAs process
; consecutive matrices. Provide at least 16-byte alignment for all arrays.
@lhs = internal addrspace(3) global [32 x <4 x i32>] undef, align 16
@rhs = internal addrspace(3) global [16 x <4 x i32>] undef, align 16

declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare void @llvm.nvvm.cp.async.cg.shared.global.16(ptr addrspace(3), ptr addrspace(1))
declare void @llvm.nvvm.cp.async.ca.shared.global.8(ptr addrspace(3), ptr addrspace(1))
declare void @llvm.nvvm.cp.async.commit.group()
declare void @llvm.nvvm.cp.async.wait.group(i32 immarg)
declare void @llvm.nvvm.bar.warp.sync(i32)
declare {i32, i32, i32, i32} @llvm.nvvm.ldmatrix.sync.aligned.m8n8.x4.b16.p3(ptr addrspace(3))
declare {i32, i32} @llvm.nvvm.ldmatrix.sync.aligned.m8n8.x2.trans.b16.p3(ptr addrspace(3))
declare {float, float, float, float} @llvm.nvvm.mma.m16n8k16.row.col.bf16(
    i32, i32, i32, i32, i32, i32, float, float, float, float)

define void @staged_mma(ptr %out, ptr addrspace(1) %a, ptr addrspace(1) %b) {
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %tile = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = shl i32 %tile, 5
  %idx = add i32 %base, %t
  %i = zext i32 %idx to i64
  %ga = getelementptr <4 x i32>, ptr addrspace(1) %a, i64 %i
  %gb = getelementptr <2 x i32>, ptr addrspace(1) %b, i64 %i
  %sa = getelementptr <4 x i32>, ptr addrspace(3) @lhs, i32 %t
  %sb = getelementptr <2 x i32>, ptr addrspace(3) @rhs, i32 %t
  call void @llvm.nvvm.cp.async.cg.shared.global.16(ptr addrspace(3) %sa, ptr addrspace(1) %ga)
  call void @llvm.nvvm.cp.async.commit.group()
  call void @llvm.nvvm.cp.async.ca.shared.global.8(ptr addrspace(3) %sb, ptr addrspace(1) %gb)
  call void @llvm.nvvm.cp.async.commit.group()

  ; LDSM supplies one matrix row per contributing lane.
  %row = and i32 %t, 15
  %right = lshr i32 %t, 4
  %twice = shl i32 %row, 1
  %segment = add i32 %twice, %right
  %ap = getelementptr <4 x i32>, ptr addrspace(3) @lhs, i32 %segment
  %bp = getelementptr <4 x i32>, ptr addrspace(3) @rhs, i32 %row
  call void @llvm.nvvm.cp.async.wait.group(i32 1)
  call void @llvm.nvvm.bar.warp.sync(i32 -1)
  %A = call {i32, i32, i32, i32} @llvm.nvvm.ldmatrix.sync.aligned.m8n8.x4.b16.p3(ptr addrspace(3) %ap)
  call void @llvm.nvvm.cp.async.wait.group(i32 0)
  call void @llvm.nvvm.bar.warp.sync(i32 -1)
  %B = call {i32, i32} @llvm.nvvm.ldmatrix.sync.aligned.m8n8.x2.trans.b16.p3(ptr addrspace(3) %bp)
  %a0 = extractvalue {i32, i32, i32, i32} %A, 0
  %a1 = extractvalue {i32, i32, i32, i32} %A, 1
  %a2 = extractvalue {i32, i32, i32, i32} %A, 2
  %a3 = extractvalue {i32, i32, i32, i32} %A, 3
  %b0 = extractvalue {i32, i32} %B, 0
  %b1 = extractvalue {i32, i32} %B, 1
  %D = call {float, float, float, float} @llvm.nvvm.mma.m16n8k16.row.col.bf16(
      i32 %a0, i32 %a1, i32 %a2, i32 %a3, i32 %b0, i32 %b1,
      float 0.0, float 0.0, float 0.0, float 0.0)
  %d0 = extractvalue {float, float, float, float} %D, 0
  %d1 = extractvalue {float, float, float, float} %D, 1
  %d2 = extractvalue {float, float, float, float} %D, 2
  %d3 = extractvalue {float, float, float, float} %D, 3

  ; Pairs of adjacent columns, row groups separated by eight rows.
  %u0 = insertelement <2 x float> poison, float %d0, i32 0
  %u1 = insertelement <2 x float> %u0, float %d1, i32 1
  %v0 = insertelement <2 x float> poison, float %d2, i32 0
  %v1 = insertelement <2 x float> %v0, float %d3, i32 1
  %start = shl i32 %tile, 6
  %dest = add i32 %start, %t
  %off = zext i32 %dest to i64
  %lo = getelementptr <2 x float>, ptr %out, i64 %off
  %hi = getelementptr <2 x float>, ptr %lo, i64 32
  store <2 x float> %u1, ptr %lo, align 8
  store <2 x float> %v1, ptr %hi, align 8
  ret void
}
