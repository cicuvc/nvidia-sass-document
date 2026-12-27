"""Shared object layout, address spaces and converged CTA exchange."""
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack


STATIC = (EXAMPLES / "shared.ll").read_text()
DYNAMIC = STATIC.replace("internal addrspace(3) global [128 x i32] undef",
                         "external addrspace(3) global [0 x i32]")
WIDE = 'target datalayout = "e-p:64:64-i64:64-p3:64:64"\n' + STATIC
CAST = WIDE.replace("ptr addrspace(3) @tile",
                    "ptr addrspacecast (ptr addrspace(3) @tile to ptr)").replace(
                        "ptr addrspace(3) %", "ptr %")


class Shared(unittest.TestCase):
    def test_infer(self):
        for source in (STATIC, WIDE, CAST, DYNAMIC):
            image = compile_ir(source)
            expected = 0 if source == DYNAMIC else 512
            with self.subTest(expected=expected):
                self.assertEqual(image.allocation.kernel.shared, expected)
                self.assertEqual(image.sass.count("+0x400]"), 2)
                self.assertEqual(image.sass.count("IMAD.WIDE"), 2)
                self.assertLess(image.sass.index("STS "), image.sass.index("BAR.SYNC"))
                self.assertLess(image.sass.index("BAR.SYNC"), image.sass.index("LDS "))
                self.assertEqual("#pragma SHARED(512)" in image.sass, bool(expected))

    def test_layout(self):
        source = """
        @a = internal addrspace(3) global [3 x i32] undef, align 4
        @b = internal addrspace(3) global i64 undef, align 8
        @unused = internal addrspace(3) global [20000 x i32] undef
        @z = external addrspace(3) global [0 x i32], align 32
        define void @k() {
          store volatile i32 1, ptr addrspace(3) @a, align 4
          store volatile i64 2, ptr addrspace(3) @b, align 8
          store volatile i32 3, ptr addrspace(3) @z, align 4
          ret void
        }
        """
        k = select_ir(source)
        self.assertEqual(k.shared, 32)
        self.assertIn("STS.64", compile_ir(source).sass)
        for old, new, reason in [
            ("i64 undef", "i64 123", "uninitialized"),
            ("[3 x i32]", "[13000 x i32]", "48 KiB"),
            ("[0 x i32]", "[4 x i32]", "zero-length"),
            ("align 32", "align 2048", "alignment"),
        ]:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                select_ir(source.replace(old, new))

    def test_barrier(self):
        barrier = "call void @llvm.nvvm.barrier.cta.sync.aligned.all"
        for new, reason in [
            (barrier + "(i32 16)", "barrier number"),
            (barrier + "(i32 %t)", "barrier number"),
            ("%test = icmp eq i32 %t, 0\nbr i1 %test, label %a, label %b\n"
             "a:\nret void\nb:\n" + barrier + "(i32 0)", "reconverged"),
        ]:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                select_ir(STATIC.replace(barrier + "(i32 0)", new))
        legacy = STATIC.replace("barrier.cta.sync.aligned.all(i32)", "barrier0()").replace(
            "barrier.cta.sync.aligned.all(i32 0)", "barrier0()")
        self.assertIn("BAR.SYNC 0x0", compile_ir(legacy).sass)

    @GPU
    def test_cta_reverse(self):
        n = 128 * 33
        src = [17*i + 31 for i in range(n)]
        expected = pack("I", [src[i ^ 127] + ((i ^ 127) & 127) for i in range(n)])
        for source in (STATIC, WIDE, CAST, DYNAMIC):
            for mode in ("default", "tuned"):
                with self.subTest(mode=mode, dynamic=source == DYNAMIC):
                    image = compile_ir(source, schedule_mode=mode)
                    out = launch(image, [bytes(4*n), pack("I", src)], block=128, grid=n//128,
                                 shared_mem=512 if source == DYNAMIC else 0)[0]
                    self.assertEqual(out, expected)


if __name__ == "__main__":
    unittest.main()
