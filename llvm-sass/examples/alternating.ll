; One CTA, one i32 per thread in each buffer. Start at zero.
; Even iterations add src[tid], odd iterations multiply by three.
; Keep the load in the loop so branch-specific scoreboard waits are visible.
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()

define void @alternating(ptr %out, ptr %src, i32 %count) {
entry:
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %idx = zext i32 %tid to i64
  %p = getelementptr i32, ptr %src, i64 %idx
  %q = getelementptr i32, ptr %out, i64 %idx
  %empty = icmp eq i32 %count, 0
  br i1 %empty, label %done, label %loop

loop:
  %i = phi i32 [0, %entry], [%j, %latch]
  %acc = phi i32 [0, %entry], [%next, %latch]
  %parity = and i32 %i, 1
  %even = icmp eq i32 %parity, 0
  br i1 %even, label %add, label %mul

add:
  %v = load volatile i32, ptr %p, align 4
  %sum = add i32 %v, %acc
  br label %latch

mul:
  %scaled = mul i32 %acc, 3
  br label %latch

latch:
  %next = phi i32 [%sum, %add], [%scaled, %mul]
  %j = add i32 %i, 1
  %stop = icmp eq i32 %j, %count
  br i1 %stop, label %done, label %loop

done:
  %answer = phi i32 [0, %entry], [%next, %latch]
  store i32 %answer, ptr %q, align 4
  ret void
}
