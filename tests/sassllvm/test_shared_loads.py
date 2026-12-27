"""Alignment proofs and motion barriers for LDS.64 and LDS.128."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack


def planes(stride=4, bias=0, *, wide=False, barrier="", align=4, volatile="", pin=""):
    layout = 'target datalayout = "e-p:64:64-i64:64-p3:64:64"' if wide else ""
    return f"""
    {layout}
    {TID}
    @tile = internal addrspace(3) global [1024 x i32] undef, align 16
    declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
    define void @k(ptr %out) {{
      %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %off = mul i32 %tid, {stride}
      %idx = add i32 %off, {bias}
      %base = getelementptr i32, ptr addrspace(3) @tile, i32 %idx
      %p1 = getelementptr i32, ptr addrspace(3) %base, i32 1
      %p2 = getelementptr i32, ptr addrspace(3) %base, i32 2
      %p3 = getelementptr i32, ptr addrspace(3) %base, i32 3
      store i32 %tid, ptr addrspace(3) %base, align 4
      store i32 15, ptr addrspace(3) %p1, align 4
      store i32 %off, ptr addrspace(3) %p2, align 4
      store i32 31, ptr addrspace(3) %p3, align 4
      call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
      %a = load {volatile} i32, ptr addrspace(3) %base, align {align}{pin}
      {barrier}
      %b = load i32, ptr addrspace(3) %p1, align 4
      %c = load i32, ptr addrspace(3) %p2, align 4
      %d = load i32, ptr addrspace(3) %p3, align 4
      %v = sub i32 %a, %b
      %w = add i32 %v, %c
      %r = xor i32 %w, %d
      %idx64 = zext i32 %tid to i64
      %dest = getelementptr i32, ptr %out, i64 %idx64
      store i32 %r, ptr %dest
      ret void
    }}
    !0 = !{{!"R20"}}
    """


SYNC = "call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)"
REWRITE = "store i32 33, ptr addrspace(3) %p1, align 4"


class SharedLoads(unittest.TestCase):
    def test_stride_and_bias_alignment(self):
        for stride, bias, align, widths in [
            (4, 0, 4, (1, 0, 0)), (2, 0, 4, (0, 2, 0)),
            (1, 0, 4, (0, 0, 4)), (1, 0, 16, (1, 0, 0)),
            (4, 1, 4, (0, 1, 2)), (4, 2, 4, (0, 2, 0)),
        ]:
            for wide in (False, True):
                with self.subTest(stride=stride, bias=bias, wide=wide, align=align):
                    image = compile_ir(planes(stride, bias, align=align, wide=wide))
                    self.assertEqual(tuple(image.sass.count("LDS" + suffix)
                                           for suffix in (".128 ", ".64 ", " ")), widths)

    def test_protected_boundaries(self):
        for opts in (dict(volatile="volatile"), dict(pin=", !sass.bind !0"),
                     dict(barrier=SYNC), dict(barrier=REWRITE),
                     dict(barrier='call void asm sideeffect "NOP;", "~{memory}"()')):
            with self.subTest(opts=opts):
                image = compile_ir(planes(**opts))
                self.assertNotIn("LDS.128", image.sass)
                self.assertEqual(image.sass.count("LDS.64"), 1)
                if "pin" in opts:
                    self.assertIn("LDS R20,", image.sass)

    @GPU
    def test_data_and_intervening_store(self):
        for opts, sub in (({}, 15), (dict(wide=True), 15), (dict(bias=2), 15),
                          (dict(barrier=REWRITE), 33)):
            for mode in ("default", "tuned"):
                with self.subTest(opts=opts, mode=mode):
                    image = compile_ir(planes(**opts), schedule_mode=mode)
                    expected = [((i*5 - sub) ^ 31) & 0xffffffff for i in range(128)]
                    self.assertEqual(launch(image, [bytes(512)], block=128)[0], pack("I", expected))


if __name__ == "__main__":
    unittest.main()
