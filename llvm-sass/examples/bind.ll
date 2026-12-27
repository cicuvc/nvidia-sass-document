; Pin a pointer pair and two SSA results. Leave R0, R1 and UR0 free
; for other code across the entire kernel.
define void @bound(ptr "sass.bind"="R8" %dst, i32 %x) "sass.reserve"="R0,R1,UR0" {
entry:
  %lt = icmp ult i32 %x, 16, !sass.bind !0
  %twice = add i32 %x, %x, !sass.bind !1
  %r = select i1 %lt, i32 %twice, i32 %x
  store i32 %r, ptr %dst, align 4
  ret void
}

!0 = !{!"P3"}
!1 = !{!"R12"}
