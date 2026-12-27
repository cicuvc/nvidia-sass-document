; Fixed constraints apply at the assembly boundary. %x still lives beyond it.
define void @fixed(ptr %out, i32 %x) {
  %r = call i32 asm sideeffect "IADD $0, PT, $1, 0x10;", "={R12},{R15}" (i32 %x)
  %s = add i32 %x, %r
  store i32 %s, ptr %out, align 4
  ret void
}

; A declared scratch word must be written before any use in the template.
define void @scratch(ptr %out, i32 %x) {
  %r = call i32 asm sideeffect "MOV R7, $1; IADD $0, PT, R7, $1;", "=r,r,~{R7}" (i32 %x)
  store i32 %r, ptr %out, align 4
  ret void
}

; LLVM type fixes the group width. $0 expands to {R8,R9}.
define void @group(ptr %out, i64 %x) {
  call void asm sideeffect "STG.E.64 [$0], $1;", "{R8},{R16},~{memory}" (ptr %out, i64 %x)
  ret void
}

define void @tied(ptr %out, i32 %x) {
  %r = call i32 asm sideeffect "IADD $0, PT, $1, 0x10;", "={R12},0" (i32 %x)
  %s = add i32 %x, %r
  store i32 %s, ptr %out, align 4
  ret void
}

define void @twice(ptr %out, i32 %x) {
  %a = call i32 asm sideeffect "IADD $0, PT, $1, $2;", "={R12},{R15},n" (i32 %x, i32 1)
  %b = call i32 asm sideeffect "IADD $0, PT, $1, $2;", "={R12},{R15},n" (i32 %x, i32 2)
  %s = add i32 %a, %b
  store i32 %s, ptr %out, align 4
  ret void
}

define void @pred(ptr %out, i32 %x) {
  %a = call i1 asm sideeffect "ISETP.LT.U32.AND $0, PT, $1, 0x10, PT;", "={P2},r" (i32 %x)
  %b = select i1 %a, i32 5, i32 17
  store i32 %b, ptr %out, align 4
  ret void
}
