; Compute one Fibonacci number per thread. Two PHIs exchange values
; simultaneously on the backedge, and different lanes exit at different times.
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()

define void @fib(ptr %out) {
entry:
  %n = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  br label %loop

loop:
  %i = phi i32 [ 0, %entry ], [ %next, %step ]
  %a = phi i32 [ 0, %entry ], [ %b, %step ]
  %b = phi i32 [ 1, %entry ], [ %sum, %step ]
  %stop = icmp eq i32 %i, %n
  br i1 %stop, label %done, label %step

step:
  %sum = add i32 %a, %b
  %next = add i32 %i, 1
  br label %loop

done:
  %off = zext i32 %n to i64
  %dst = getelementptr i32, ptr %out, i64 %off
  store i32 %a, ptr %dst, align 4
  ret void
}
