declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare i32 @llvm.nvvm.redux.sync.add(i32, i32)
define void @global_tickets(ptr %out, ptr addrspace(1) %src, i32 %shift) {
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %bidx = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %bidx, 128
  %idx = add i32 %base, %t
  %i = zext i32 %idx to i64
  %group = shl i32 1, %shift
  %mask = add i32 %group, -1
  %decr = shl i32 4, %shift
  %lane = and i32 %t, %mask
  %first = icmp eq i32 %lane, 0
  %w = lshr i32 %idx, %shift
  %wi = zext i32 %w to i64
  %addr = getelementptr i32, ptr addrspace(1) %src, i64 %wi
  %x0 = atomicrmw add ptr addrspace(1) %addr, i32 1 syncscope("gpu") monotonic
  %x1 = atomicrmw add ptr addrspace(1) %addr, i32 1 syncscope("gpu") monotonic
  %x2 = atomicrmw add ptr addrspace(1) %addr, i32 1 syncscope("gpu") monotonic
  %x3 = atomicrmw add ptr addrspace(1) %addr, i32 1 syncscope("gpu") monotonic
  %s0 = add i32 %x0, %x1
  %s1 = add i32 %x2, %x3
  %sum = add i32 %s0, %s1
  %result = call i32 @llvm.nvvm.redux.sync.add(i32 %sum, i32 -1)
  br i1 %first, label %restore, label %finish
restore:
  %unused = atomicrmw sub ptr addrspace(1) %addr, i32 %decr syncscope("gpu") monotonic
  br label %finish
finish:
  %dst = getelementptr i32, ptr %out, i64 %i
  store i32 %result, ptr %dst, align 4
  ret void
}
