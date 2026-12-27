; Sum 128 elements per CTA modulo 2^32. Launch 128 threads and supply n.
; Out-of-range lanes contribute zero and participate in every collective.
@partials = internal addrspace(3) global [4 x i32] undef, align 16

declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare i32 @llvm.nvvm.redux.sync.add(i32, i32)
declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)

define void @reduce_tail(ptr %out, ptr %input, i32 %n) {
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %b = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %b, 128
  %idx = add i32 %base, %t
  %valid = icmp ult i32 %idx, %n
  br i1 %valid, label %read, label %sum
read:
  %i = zext i32 %idx to i64
  %p = getelementptr i32, ptr %input, i64 %i
  %x = load i32, ptr %p
  br label %sum
sum:
  %v = phi i32 [ %x, %read ], [ 0, %entry ]
  %s = call i32 @llvm.nvvm.redux.sync.add(i32 %v, i32 -1)
  %lane = and i32 %t, 31
  %first = icmp eq i32 %lane, 0
  br i1 %first, label %publish, label %sync
publish:
  %w = lshr i32 %t, 5
  %q = getelementptr i32, ptr addrspace(3) @partials, i32 %w
  store i32 %s, ptr addrspace(3) %q
  br label %sync
sync:
  call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
  %owner = icmp ult i32 %t, 4
  br i1 %owner, label %gather, label %finish
gather:
  %part = getelementptr i32, ptr addrspace(3) @partials, i32 %t
  %term = load i32, ptr addrspace(3) %part
  br label %finish
finish:
  %u = phi i32 [ %term, %gather ], [ 0, %sync ]
  %total = call i32 @llvm.nvvm.redux.sync.add(i32 %u, i32 -1)
  %leader = icmp eq i32 %t, 0
  br i1 %leader, label %write, label %exit
write:
  %block = zext i32 %b to i64
  %dst = getelementptr i32, ptr %out, i64 %block
  store i32 %total, ptr %dst
  br label %exit
exit:
  ret void
}
