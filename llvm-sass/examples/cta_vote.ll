; One CTA. For each thread emit the number of tids below %n,
; then one bit each for any (bit 16) and all (bit 17).
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.barrier.cta.red.popc.aligned.all(i32, i1)
declare i1 @llvm.nvvm.barrier.cta.red.or.aligned.all(i32, i1)
declare i1 @llvm.nvvm.barrier.cta.red.and.aligned.all(i32, i1)

define void @cta_vote(ptr %out, i32 %n) {
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %p = icmp ult i32 %t, %n
  %count = call i32 @llvm.nvvm.barrier.cta.red.popc.aligned.all(i32 0, i1 %p)
  %any = call i1 @llvm.nvvm.barrier.cta.red.or.aligned.all(i32 1, i1 %p)
  %all = call i1 @llvm.nvvm.barrier.cta.red.and.aligned.all(i32 1, i1 %p)
  %a = select i1 %any, i32 65536, i32 0
  %b = select i1 %all, i32 131072, i32 0
  %flags = or i32 %a, %b
  %r = or i32 %flags, %count
  %dst = getelementptr i32, ptr %out, i32 %t
  store i32 %r, ptr %dst, align 4
  ret void
}
