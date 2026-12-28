; One 32-thread CTA. Look up repeating groups of signed 16-bit values,
; multiply in i32 and write 32 naturally aligned i32 words to %out.
@scale = internal addrspace(4) constant i32 17, align 4
@table = internal addrspace(4) constant [8 x i16]
    [i16 0, i16 1, i16 -2, i16 3, i16 127, i16 -128, i16 32767, i16 -32768], align 16

declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()

define void @table_lookup(ptr %out) {
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %i = and i32 %tid, 7
  %factor = load i32, ptr addrspace(4) @scale, align 4
  %src = getelementptr [8 x i16], ptr addrspace(4) @table, i32 0, i32 %i
  %v = load i16, ptr addrspace(4) %src, align 2
  %w = sext i16 %v to i32
  %r = mul i32 %w, %factor
  %dst = getelementptr i32, ptr %out, i32 %tid
  store i32 %r, ptr %dst, align 4
  ret void
}
