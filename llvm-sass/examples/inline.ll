; The tied input is overwritten; its original value is also live after asm.
; Operand 3 is an inline integer constant, operand 0 is early-clobbered.
define void @inline_mad(ptr %out, i32 %a, i32 %b) {
  %r = call i32 asm sideeffect
      "IADD $0, PT, $1, $2; IMAD $0, $0, $3, $2;",
      "=&r,0,r,n,~{memory}"(i32 %a, i32 %b, i32 7)
  %result = add i32 %r, %a
  store i32 %result, ptr %out, align 4
  ret void
}
