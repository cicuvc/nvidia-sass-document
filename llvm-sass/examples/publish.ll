; Launch 64 threads per CTA. Allocate three arrays of gridDim.x i32 words,
; with flags and output initially zero. Thread 0 publishes one payload.
; Thread 32 polls for a bounded time, leaving zero on timeout.
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()

define void @publish(ptr %out, ptr %flags, ptr %data) {
entry:
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %cta = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %flag = getelementptr i32, ptr %flags, i32 %cta
  %payload = getelementptr i32, ptr %data, i32 %cta
  %writer = icmp eq i32 %tid, 0
  br i1 %writer, label %write, label %other
write:
  %v = add i32 %cta, 100
  store i32 %v, ptr %payload, align 4
  store atomic i32 1, ptr %flag syncscope("gpu") release, align 4
  br label %done
other:
  %reader = icmp eq i32 %tid, 32
  br i1 %reader, label %poll, label %done
poll:
  %n = phi i32 [ 0, %other ], [ %next, %wait ]
  %seen = load atomic i32, ptr %flag syncscope("gpu") acquire, align 4
  %ready = icmp eq i32 %seen, 1
  br i1 %ready, label %read, label %wait
wait:
  %next = add i32 %n, 1
  %again = icmp ult i32 %next, 256
  br i1 %again, label %poll, label %done
read:
  %value = load i32, ptr %payload, align 4
  %dst = getelementptr i32, ptr %out, i32 %cta
  store i32 %value, ptr %dst, align 4
  br label %done
done:
  ret void
}
