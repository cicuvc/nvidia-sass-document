; C[M,N] = A[M,K] * B[K,N]. Contiguous row major, BF16 in and out, FP32 accumulators.
; Launch grid=(N/8,M/16), block=(32,). M,N,K positive multiples of 16,8,16.
; Arguments (C,A,B,N,K). 16-byte aligned pointers, 32-bit unsigned element offsets.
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

declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.y()

define void @bf16_hgemm(ptr addrspace(1) %c, ptr addrspace(1) %a, ptr addrspace(1) %b, i32 %n, i32 %k) {
entry:
  %lane = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %bx = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %by = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.y()
  %m0 = shl i32 %by, 4
  %n0 = shl i32 %bx, 3

  ; Lanes 2*i and 2*i+1 copy row i of both panels.
  %r = lshr i32 %lane, 1
  %odd = and i32 %lane, 1
  %arow = add i32 %m0, %r
  %abase = mul i32 %arow, %k
  %acol = shl i32 %odd, 3
  %a0 = add i32 %abase, %acol
  %bbase = mul i32 %r, %n
  %bhalf = shl i32 %odd, 2
  %bcol = add i32 %n0, %bhalf
  %b0 = add i32 %bbase, %bcol
  %sa = getelementptr <4 x i32>, ptr addrspace(3) @lhs, i32 %lane
  %sb = getelementptr <2 x i32>, ptr addrspace(3) @rhs, i32 %lane

  ; Each group of eight lanes supplies the row addresses of one 8x8 submatrix.
  %row = and i32 %lane, 15
  %right = lshr i32 %lane, 4
  %twice = shl i32 %row, 1
  %segment = add i32 %twice, %right
  %ap = getelementptr <4 x i32>, ptr addrspace(3) @lhs, i32 %segment
  %bp = getelementptr <4 x i32>, ptr addrspace(3) @rhs, i32 %row
  br label %loop

loop:
  %p = phi i32 [0, %entry], [%next, %loop]
  %c0 = phi float [0.0, %entry], [%d0, %loop]
  %c1 = phi float [0.0, %entry], [%d1, %loop]
  %c2 = phi float [0.0, %entry], [%d2, %loop]
  %c3 = phi float [0.0, %entry], [%d3, %loop]
  %ai = add i32 %a0, %p
  %bpanel = mul i32 %p, %n
  %bi = add i32 %b0, %bpanel
  %ia = zext i32 %ai to i64
  %ib = zext i32 %bi to i64
  %ga = getelementptr i16, ptr addrspace(1) %a, i64 %ia
  %gb = getelementptr i16, ptr addrspace(1) %b, i64 %ib
  call void @llvm.nvvm.cp.async.cg.shared.global.16(ptr addrspace(3) %sa, ptr addrspace(1) %ga)
  call void @llvm.nvvm.cp.async.ca.shared.global.8(ptr addrspace(3) %sb, ptr addrspace(1) %gb)
  call void @llvm.nvvm.cp.async.commit.group()
  call void @llvm.nvvm.cp.async.wait.group(i32 0)
  call void @llvm.nvvm.bar.warp.sync(i32 -1)
  %A = call {i32, i32, i32, i32} @llvm.nvvm.ldmatrix.sync.aligned.m8n8.x4.b16.p3(ptr addrspace(3) %ap)
  %B = call {i32, i32} @llvm.nvvm.ldmatrix.sync.aligned.m8n8.x2.trans.b16.p3(ptr addrspace(3) %bp)
  call void @llvm.nvvm.bar.warp.sync(i32 -1)
  %a_0 = extractvalue {i32, i32, i32, i32} %A, 0
  %a_1 = extractvalue {i32, i32, i32, i32} %A, 1
  %a_2 = extractvalue {i32, i32, i32, i32} %A, 2
  %a_3 = extractvalue {i32, i32, i32, i32} %A, 3
  %b_0 = extractvalue {i32, i32} %B, 0
  %b_1 = extractvalue {i32, i32} %B, 1
  %D = call {float, float, float, float} @llvm.nvvm.mma.m16n8k16.row.col.bf16(
    i32 %a_0, i32 %a_1, i32 %a_2, i32 %a_3, i32 %b_0, i32 %b_1,
    float %c0, float %c1, float %c2, float %c3)
  %d0 = extractvalue {float, float, float, float} %D, 0
  %d1 = extractvalue {float, float, float, float} %D, 1
  %d2 = extractvalue {float, float, float, float} %D, 2
  %d3 = extractvalue {float, float, float, float} %D, 3
  %next = add i32 %p, 16
  %more = icmp ult i32 %next, %k
  br i1 %more, label %loop, label %store

store:
  ; Lane 4*i+j owns columns 2*j..2*j+1 of rows i and i+8.
  %group = lshr i32 %lane, 2
  %thread = and i32 %lane, 3
  %row0 = add i32 %m0, %group
  %pair = shl i32 %thread, 1
  %col = add i32 %n0, %pair
  %cbase = mul i32 %row0, %n
  %clo = add i32 %cbase, %col
  %delta = shl i32 %n, 3
  %chi = add i32 %clo, %delta
  %ilo = zext i32 %clo to i64
  %ihi = zext i32 %chi to i64
  %lo = getelementptr bfloat, ptr addrspace(1) %c, i64 %ilo
  %hi = getelementptr bfloat, ptr addrspace(1) %c, i64 %ihi
  %u0 = insertelement <2 x float> poison, float %d0, i32 0
  %u1 = insertelement <2 x float> %u0, float %d1, i32 1
  %v0 = insertelement <2 x float> poison, float %d2, i32 0
  %v1 = insertelement <2 x float> %v0, float %d3, i32 1
  %p0 = fptrunc <2 x float> %u1 to <2 x bfloat>
  %p1 = fptrunc <2 x float> %v1 to <2 x bfloat>
  store <2 x bfloat> %p0, ptr addrspace(1) %lo, align 4
  store <2 x bfloat> %p1, ptr addrspace(1) %hi, align 4
  ret void
}
