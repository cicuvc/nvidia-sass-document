"""Consecutive scalar globals, 64-bit offsets, and motion barriers."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack


def stream(*, space=0, first=4, ptr_align=4, stride=4, offset=0,
           second=4, barrier="", pin="", qualifier=""):
    ptr = "ptr addrspace(1)" if space else "ptr"
    return f"""
    {TID}
    define void @k(ptr %out, {ptr} align {ptr_align} %src) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %i = zext i32 %t to i64
      %row = mul i64 %i, {stride}
      %base = getelementptr i32, {ptr} %src, i64 %row
      %p = getelementptr i32, {ptr} %base, i64 {offset}
      %p1 = getelementptr i8, {ptr} %p, i64 {second}
      %p2 = getelementptr i8, {ptr} %p, i64 8
      %p3 = getelementptr i8, {ptr} %p, i64 12
      %a = load i32, {ptr} %p, align {first}
      {barrier}
      %b = load {qualifier} i32, {ptr} %p1, align 4{pin}
      %c = load i32, {ptr} %p2, align 4
      %d = load i32, {ptr} %p3, align 4
      %ab = sub i32 %a, %b
      %cd = mul i32 %c, %d
      %r = xor i32 %ab, %cd
      %dest = getelementptr i32, ptr %out, i64 %i
      store i32 %r, ptr %dest
      ret void
    }}
    !0 = !{{!"R20"}}
    """


class WideLoads(unittest.TestCase):
    def test_alignment(self):
        cases = [({}, (0, 0, 4)), (dict(first=8), (0, 1, 2)),
                 (dict(first=16), (1, 0, 0)), (dict(ptr_align=16), (1, 0, 0)),
                 (dict(ptr_align=16, stride=2), (0, 2, 0)),
                 (dict(ptr_align=16, stride=1), (0, 0, 4)),
                 (dict(ptr_align=16, offset=2), (0, 2, 0)),
                 (dict(ptr_align=16, offset=1), (0, 1, 2)),
                 (dict(first=16, second=2**32 + 4), (0, 0, 4)),
                 (dict(first=16, second=4 - 2**32), (0, 0, 4))]
        for space in (0, 1):
            for opts, widths in cases:
                with self.subTest(opts=opts, space=space):
                    sass = compile_ir(stream(space=space, **opts)).sass
                    self.assertEqual(tuple(sass.count("LDG.E" + suffix)
                                           for suffix in (".128 ", ".64 ", " ")), widths)

    def test_boundaries(self):
        for opts in (dict(barrier="store i32 12, ptr %p1"),
                     dict(barrier='call void asm sideeffect "NOP;", "~{memory}"()'),
                     dict(barrier="fence seq_cst"), dict(qualifier="volatile"),
                     dict(pin=", !sass.bind !0")):
            with self.subTest(opts=opts):
                sass = compile_ir(stream(first=16, **opts)).sass
                self.assertEqual(sass.count("LDG.E "), 4)
                if "pin" in opts:
                    self.assertIn("LDG.E R20,", sass)

    @GPU
    def test_results(self):
        src = [(x*103 + 47) & 0xffffffff for x in range(1028)]
        for space in (0, 1):
            for off in (0, 1, 2):
                for mode in ("default", "tuned"):
                    with self.subTest(space=space, off=off, mode=mode):
                        im = compile_ir(stream(space=space, ptr_align=16, offset=off),
                                        schedule_mode=mode)
                        expected = []
                        for i in range(off, 1024, 4):
                            a, b, c, d = src[i:i+4]
                            expected.append(((a-b) ^ (c*d)) & 0xffffffff)
                        out = launch(im, [bytes(1024), pack("I", src)], block=256)[0]
                        self.assertEqual(out, pack("I", expected))


if __name__ == "__main__":
    unittest.main()
