"""Shared access folding operates on the low word of a byte address."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack


def two_planes(width, pin=""):
    return f"""
    target datalayout = "e-p:64:64-i64:64-p3:{width}:{width}"
    {TID}
    declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
    @tile = internal addrspace(3) global [258 x i32] undef, align 16
    define void @two_planes(ptr %out) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %square = mul i32 %t, %t
      %stride = shl nuw nsw i32 %t, 1{pin}
      %offset = add i32 %stride, 2
      %second = add i32 130, %stride
      %a = getelementptr i32, ptr addrspace(3) @tile, i32 %offset
      %b = getelementptr i32, ptr addrspace(3) @tile, i32 %second
      store i32 %t, ptr addrspace(3) %a
      store i32 %square, ptr addrspace(3) %b
      call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
      %reverse = sub i32 63, %t
      %even = mul i32 2, %reverse
      %j = add i32 %even, 2
      %p = getelementptr i32, ptr addrspace(3) @tile, i32 %j
      %q = getelementptr i32, ptr addrspace(3) %p, i32 128
      %x = load i32, ptr addrspace(3) %p
      %y = load i32, ptr addrspace(3) %q
      %r = add i32 %x, %y
      %idx = zext i32 %t to i64
      %dst = getelementptr i32, ptr %out, i64 %idx
      store i32 %r, ptr %dst
      ret void
    }}
    !0 = !{{!"R18"}}
    """


class SharedAddress(unittest.TestCase):
    def test_affine_bases_and_binding(self):
        for w in (32, 64):
            with self.subTest(w=w):
                sass = compile_ir(two_planes(w)).sass
                for offset in (0x408, 0x608, 0x600, 0x800):
                    self.assertIn(f"+{offset:#x}]", sass)
                self.assertEqual(sass.count(", 0x8, RZ"), 1)
                self.assertEqual(sass.count(", 0xfffffff8, RZ"), 1)
                self.assertNotIn("SHF.", sass)
                bound = compile_ir(two_planes(w, ", !sass.bind !0")).sass
                self.assertIn(" R18,", bound)
                self.assertIn(", R18, 0x4, RZ", bound)

    @GPU
    def test_reversed_strided_reads(self):
        expected = pack("I", [x*x + x for x in reversed(range(64))])
        for width in (32, 64):
            for mode in ("default", "tuned"):
                with self.subTest(width=width, mode=mode):
                    image = compile_ir(two_planes(width), schedule_mode=mode)
                    out = launch(image, [bytes(256)], block=64)[0]
                    self.assertEqual(out, expected)


if __name__ == "__main__":
    unittest.main()
