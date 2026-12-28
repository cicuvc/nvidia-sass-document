; One CTA. Build a private lookup table for each thread and return the
; entry indexed by (%tid + %seed) mod 8. The table holds eight i32s.
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()

define void @private_table(ptr %out, i32 %seed) {
entry:
  %table = alloca [8 x i32], align 16
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  br label %fill

fill:
  %i = phi i32 [ 0, %entry ], [ %next, %fill ]
  %cell = getelementptr [8 x i32], ptr %table, i32 0, i32 %i
  %product = mul i32 %i, %tid
  %value = add i32 %product, %seed
  store i32 %value, ptr %cell, align 4
  %next = add nuw i32 %i, 1
  %done = icmp eq i32 %next, 8
  br i1 %done, label %read, label %fill

read:
  %sum = add i32 %tid, %seed
  %idx = and i32 %sum, 7
  %src = getelementptr [8 x i32], ptr %table, i32 0, i32 %idx
  %v = load i32, ptr %src, align 4
  %dst = getelementptr i32, ptr %out, i32 %tid
  store i32 %v, ptr %dst, align 4
  ret void
}
