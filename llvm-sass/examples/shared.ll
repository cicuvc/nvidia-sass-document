; Launch exactly 128 threads per CTA. Each CTA reverses a separate tile.
@tile = internal addrspace(3) global [128 x i32] undef, align 16

declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)

define void @reverse_block(ptr %out, ptr %src) {
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %ctaid = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %ctaid, 128
  %idx = add i32 %base, %t
  %i = zext i32 %idx to i64
  %s = getelementptr i32, ptr %src, i64 %i
  %x = load i32, ptr %s, align 4
  %v = add i32 %x, %t
  %p = getelementptr i32, ptr addrspace(3) @tile, i32 %t
  store i32 %v, ptr addrspace(3) %p, align 4
  call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
  %opposite = xor i32 %t, 127
  %q = getelementptr i32, ptr addrspace(3) @tile, i32 %opposite
  %r = load i32, ptr addrspace(3) %q, align 4
  %d = getelementptr i32, ptr %out, i64 %i
  store i32 %r, ptr %d, align 4
  ret void
}
