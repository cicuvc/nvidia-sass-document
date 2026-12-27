"""Natural-width bulk transfers, short tails, and overlap-safe movement."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch


def memory(op, count=None, *, width=32, src=0, dst=0, align=1, volatile=False):
    ty = f"i{width}"
    size = str(count) if count is not None else "%length"
    val = op.startswith("memset")
    name = "llvm." + op + (".p0" if val else ".p0.p0") + "." + ty
    second = "i8" if val else "ptr"
    arg = "i8 %c" if val else f"ptr align {align} %s"
    base = "%out" if op == "memmove" else "%in"
    return f"""
    declare void @{name}(ptr, {second}, {ty}, i1 immarg)
    define void @k(ptr %out, ptr %in, {ty} %length, i8 %c) {{
      %s = getelementptr i8, ptr {base}, i64 {src}
      %d = getelementptr i8, ptr %out, i64 {dst}
      call void @{name}(ptr align {align} %d, {arg}, {ty} {size}, i1 {str(volatile).lower()})
      ret void
    }}
    """


def staging(count, p3, volatile=False):
    n = str(count) if count is not None else "%length"
    vol = str(volatile).lower()
    return f"""
    target datalayout = "e-p3:{p3}:{p3}"
    @tile = internal addrspace(3) global [2048 x i8] undef, align 16
    declare void @llvm.memmove.p3.p1.i32(ptr addrspace(3), ptr addrspace(1), i32, i1 immarg)
    declare void @llvm.memcpy.p1.p3.i32(ptr addrspace(1), ptr addrspace(3), i32, i1 immarg)
    declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
    declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
    define void @k(ptr addrspace(1) %out, ptr addrspace(1) %in, i32 %length) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %idx = mul i32 %t, 32
      %reverse = xor i32 %idx, 2016
      %s = getelementptr i8, ptr addrspace(1) %in, i32 %idx
      %d = getelementptr i8, ptr addrspace(1) %out, i32 %idx
      %w = getelementptr i8, ptr addrspace(3) @tile, i32 %idx
      %r = getelementptr i8, ptr addrspace(3) @tile, i32 %reverse
      call void @llvm.memmove.p3.p1.i32(ptr addrspace(3) align 16 %w,
        ptr addrspace(1) align 16 %s, i32 {n}, i1 {vol})
      call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
      call void @llvm.memcpy.p1.p3.i32(ptr addrspace(1) align 16 %d,
        ptr addrspace(3) align 16 %r, i32 {n}, i1 {vol})
      ret void
    }}
    """


class MemoryIntrinsics(unittest.TestCase):
    def test_aligned_short_tail(self):
        for op in ("memcpy", "memmove", "memset", "memset.inline", "memcpy.inline"):
            with self.subTest(op=op):
                img = compile_ir(memory(op, 31, align=16))
                self.assertNotIn("BRA ", img.sass)
                for suffix in (".128", ".64", ".U16", ".U8"):
                    self.assertIn(f"STG.E{suffix} ", img.sass)
                if not op.startswith("memset"):
                    self.assertIn("LDG.E.128", img.sass)
                    self.assertLess(img.sass.rfind("LDG."), img.sass.index("STG."))

    def test_empty_and_volatile(self):
        for op in ("memcpy", "memmove", "memset"):
            self.assertNotIn("STG", compile_ir(memory(op, 0)).sass)
            img = compile_ir(memory(op, 4, align=4, volatile=True))
            self.assertEqual(img.sass.count("STG.E.U8 "), 4)
            ins = img.allocation.kernel.instructions
            self.assertTrue(all(i.effect == "fence" for i in ins if i.origin.startswith("STG")))

    def test_dynamic_main_and_residual(self):
        for op in ("memcpy", "memset", "memmove"):
            for align, suffix in ((16, ".128"), (8, ".64"), (4, ""), (2, ".U16")):
                with self.subTest(op=op, align=align):
                    sass = compile_ir(memory(op, align=align)).sass
                    self.assertIn(f"STG.E{suffix} ", sass)
                    self.assertIn("STG.E.U8 ", sass)
                    self.assertIn("BRA ", sass)

    def test_staging(self):
        for p3 in (32, 64):
            for count in (None, 23):
                img = compile_ir(staging(count, p3))
                for op in ("LDG.E.128", "STS.128", "LDS.128", "STG.E.128"):
                    self.assertIn(op, img.sass)

    @GPU
    def test_staging_reverses_two_warps(self):
        inp = bytes((i // 32 + i) % 256 for i in range(2048))
        for p3 in (32, 64):
            for volatile in (False, True):
                for count in (None, 23):
                    im = compile_ir(staging(count, p3, volatile), schedule_mode="tuned")
                    for n in ((0, 1, 17, 32) if count is None else (count,)):
                        with self.subTest(p3=p3, volatile=volatile, count=count, n=n):
                            got = launch(im, [bytes(2048), inp, n], block=64)[0]
                            expected = b"".join(inp[i:i+n] + bytes(32-n)
                                               for i in range(2016, -1, -32))
                            self.assertEqual(got, expected)

    @GPU
    def test_global_generic_overlap(self):
        ir = """
        declare void @llvm.memmove.p0.p1.i32(ptr, ptr addrspace(1), i32, i1 immarg)
        define void @k(ptr addrspace(1) %buf, i32 %length) {
          %start = addrspacecast ptr addrspace(1) %buf to ptr
          %d = getelementptr i8, ptr %start, i32 16
          call void @llvm.memmove.p0.p1.i32(ptr align 16 %d, ptr addrspace(1) align 16 %buf,
                                          i32 %length, i1 false)
          ret void
        }
        """
        im = compile_ir(ir)
        data = bytes(range(256))
        got = launch(im, [data, 235])[0]
        self.assertEqual(got, data[:16] + data[:235] + data[251:])

    @GPU
    def test_unsigned_narrow_lengths(self):
        inp = bytes(range(256))
        for op in ("memmove", "memcpy", "memset"):
            im = compile_ir(memory(op, width=8, align=4))
            initial = inp if op == "memmove" else bytes(256)
            got = launch(im, [initial, inp, 250, 34])[0]
            expected = bytes([34])*250 if op == "memset" else inp[:250]
            self.assertEqual(got, expected + initial[250:])

    @GPU
    def test_byte_ranges(self):
        out = bytes(i % 256 for i in range(512))
        inp = out[::-1]
        for op, src, dst in (("memcpy", 16, 32), ("memset", 0, 16),
                             ("memmove", 16, 32), ("memmove", 32, 16), ("memmove", 16, 16)):
            for count in (None, 31, 128, 257):
                for width in (32, 64):
                    ir = memory(op, count, width=width, src=src, dst=dst, align=16)
                    im = compile_ir(ir, schedule_mode="tuned" if width == 64 else "default")
                    lengths = (0, 1, 3, 4, 17, 32, 255) if count is None else (count,)
                    for length in lengths:
                        with self.subTest(op=op, count=count, n=length, width=width, dst=dst):
                            got = launch(im, [out, inp, length, 0x8f])[0]
                            source = out if op == "memmove" else inp
                            data = (bytes([0x8f])*length if op == "memset" else
                                    source[src:src+length])
                            self.assertEqual(got, out[:dst] + data + out[dst+length:])


if __name__ == "__main__":
    unittest.main()
