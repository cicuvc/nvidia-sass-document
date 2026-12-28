"""Shared access folding operates on the low word of a byte address."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import EXAMPLES, GPU, TID, launch, pack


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


def loop_addresses(width, pin=""):
    return f"""
    target datalayout = "e-p:64:64-i64:64-p3:{width}:{width}"
    {TID}
    declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
    @tile = internal addrspace(3) global [34 x i32] undef, align 16
    define void @loop_addresses(ptr %out) {{
    entry:
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %slot = add i32 %t, 2
      %init = getelementptr i32, ptr addrspace(3) @tile, i32 %slot
      store i32 %t, ptr addrspace(3) %init
      call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
      %rev = sub i32 31, %t{pin}
      %fixed = getelementptr i32, ptr addrspace(3) @tile, i32 %rev
      br label %loop
    loop:
      %i = phi i32 [0, %entry], [%next, %loop]
      %s = phi i32 [0, %entry], [%sum, %loop]
      %a = getelementptr i32, ptr addrspace(3) %fixed, i32 2
      %x = load volatile i32, ptr addrspace(3) %a
      %j = add i32 %t, %i
      %k = and i32 %j, 31
      %idx = add i32 %k, 2
      %b = getelementptr i32, ptr addrspace(3) @tile, i32 %idx
      %y = load volatile i32, ptr addrspace(3) %b
      %v = add i32 %x, %y
      %sum = add i32 %s, %v
      %next = add i32 %i, 1
      %more = icmp ult i32 %next, 5
      br i1 %more, label %loop, label %exit
    exit:
      %lane = zext i32 %t to i64
      %dst = getelementptr i32, ptr %out, i64 %lane
      store i32 %sum, ptr %dst
      ret void
    }}
    !0 = !{{!"R18"}}
    """


class SharedAddress(unittest.TestCase):
    def test_preheader_scaling(self):
        for width in (32, 64):
            for pin in ("", ", !sass.bind !0"):
                with self.subTest(width=width, pin=pin):
                    image = compile_ir(loop_addresses(width, pin))
                    _, entry, loop, _ = image.sass.split("#def_label")
                    self.assertIn(", R18, 0x4, RZ" if pin else ", 0xfffffffc, RZ", entry)
                    self.assertIn("+0x408]" if pin else "+0x484]", loop)
                    self.assertEqual(loop.count("LDS "), 2)
                    self.assertEqual(loop.count("IMAD "), 1)
                    self.assertIn(", 0x4, RZ", loop)

    def test_staging_addresses(self):
        image = compile_ir((EXAMPLES / "bf16_hgemm.ll").read_bytes())
        _, entry, loop, _ = image.sass.split("#def_label")
        self.assertEqual(entry.count(", 0x10, RZ"), 3)
        self.assertEqual(entry.count(", 0x8, RZ"), 1)
        self.assertNotIn(", 0x10, RZ", loop)
        self.assertNotIn(", 0x8, RZ", loop)
        self.assertEqual(loop.count("LDGSTS."), 2)
        self.assertEqual(loop.count("LDSM."), 2)
        self.assertEqual(loop.count("IMAD.WIDE."), 2)

    @GPU
    def test_fixed_and_varying_indices(self):
        expected = pack("I", [sum(31-t + (t+i) % 32 for i in range(5))
                              for t in range(32)])
        for width in (32, 64):
            for pin in ("", ", !sass.bind !0"):
                with self.subTest(width=width, pin=pin):
                    image = compile_ir(loop_addresses(width, pin))
                    self.assertEqual(launch(image, [bytes(128)], block=32)[0], expected)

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
