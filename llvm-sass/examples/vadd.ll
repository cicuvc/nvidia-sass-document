; A guarded, one-dimensional grid. The %n tail need not fill a block.
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.x()

define void @vadd(ptr addrspace(1) %out, ptr addrspace(1) %x,
                  ptr addrspace(1) %y, i32 %n) {
entry:
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %block = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %size = call i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
  %base = mul i32 %size, %block
  %id = add i32 %base, %tid
  %active = icmp ult i32 %id, %n
  br i1 %active, label %body, label %done

body:
  %i = zext i32 %id to i64
  %px = getelementptr float, ptr addrspace(1) %x, i64 %i
  %py = getelementptr float, ptr addrspace(1) %y, i64 %i
  %po = getelementptr float, ptr addrspace(1) %out, i64 %i
  %a = load float, ptr addrspace(1) %px, align 4
  %b = load float, ptr addrspace(1) %py, align 4
  %sum = fadd float %a, %b
  store float %sum, ptr addrspace(1) %po, align 4
  br label %done

done:
  ret void
}
