"""Fold only offsets outside a full-width index extension."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack


def planes():
    steps = []
    prev = "%tid"
    for n in range(8):
        offset = (n-3)*128
        steps.extend([f"%i{n} = add i64 %start, {offset}",
                      f"%p{n} = getelementptr i16, ptr %x, i64 %i{n}",
                      f"%v{n} = load i16, ptr %p{n}, align 2",
                      f"%w{n} = sext i16 %v{n} to i32",
                      f"%r{n} = add i32 {prev}, %w{n}"])
        prev = f"%r{n}"
    body = "\n".join(steps)
    return f"""
    {TID}
    define void @planes(ptr %out, ptr %x) {{
      %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %tid0 = add i32 %tid, 384
      %start = zext i32 %tid0 to i64
      %idx = zext i32 %tid to i64
      %dst = getelementptr i32, ptr %out, i64 %idx
      {body}
      store i32 {prev}, ptr %dst
      ret void
    }}
    """


def numeric(index, extension="sext", pre="", mark=""):
    # Materialize the address as data, with no access at this pointer.
    return f"""
    define void @address(ptr %out, ptr %base, i32 %x) {{
      {pre}
      %e = {extension} i32 {'%y' if pre else '%x'} to i64{mark}
      %idx = {index}
      %p = getelementptr i32, ptr %base, i64 %idx
      %r = ptrtoint ptr %p to i64
      store i64 %r, ptr %out
      ret void
    }}
    !0 = !{{!"R18"}}
    """


def pitched(ext="zext", bind="", wrap=False):
    index = ("%xy = mul i32 %x, %y\n      %stride = zext i32 %xy to i64"
             if wrap else "%stride = mul i64 %x64, %y64")
    code = f"""
    define void @pitch(ptr %out, ptr addrspace(1) %base, i32 %x, i32 %y) {{
      %x64 = {ext} i32 %x to i64
      %y64 = zext i32 %y to i64
      {index}
      %p = getelementptr i8, ptr addrspace(1) %base, i64 %stride
      %r = ptrtoint ptr addrspace(1) %p to i64
      store i64 %r, ptr %out
      ret void
    }}
    !0 = !{{!"R18"}}
    """
    return "\n".join(line + ", !sass.bind !0" if bind and f"%{bind} =" in line else line
                     for line in code.splitlines())


class Address(unittest.TestCase):
    def test_dynamic_byte_pitch(self):
        image = compile_ir(pitched())
        self.assertEqual(image.sass.count("IMAD.WIDE.U32"), 1)
        self.assertNotIn("IADD", image.sass)
        self.assertEqual(sum(i.origin == "IMAD_WIDE_REG"
                             for i in image.allocation.kernel.instructions), 1)
        for options in (dict(ext="sext"), dict(wrap=True), dict(bind="x64"),
                        dict(bind="y64"), dict(bind="stride")):
            with self.subTest(**options):
                image = compile_ir(pitched(**options))
                self.assertFalse(any(i.origin == "IMAD_WIDE_REG"
                                     for i in image.allocation.kernel.instructions))
                if "bind" in options:
                    self.assertIn("R18", image.sass)
                    self.assertIn("R19", image.sass)

    def test_reuse_commuted_pitch(self):
        ir = pitched().replace("      ret void", """
          %rev = mul i64 %y64, %x64
          %q = getelementptr i8, ptr addrspace(1) %base, i64 %rev
          %j = ptrtoint ptr addrspace(1) %q to i64
          %second = getelementptr i64, ptr %out, i64 1
          store i64 %j, ptr %second
          ret void""")
        image = compile_ir(ir)
        self.assertEqual(image.sass.count("IMAD.WIDE.U32"), 1)
        self.assertEqual(image.sass.count("STG.E.64"), 2)

    @GPU
    def test_dynamic_pitch_carry(self):
        base = 0x77553311fffffffc
        mask = (1 << 64) - 1
        for opts, product in [
            ({}, lambda x, y: x * y),
            (dict(ext="sext"), lambda x, y: (x - (1 << 32) if x >> 31 else x) * y),
            (dict(wrap=True), lambda x, y: (x * y) & 0xffffffff),
        ]:
            image = compile_ir(pitched(**opts))
            for x, y in ((0, 7), (3, 4), (65536, 65536), (0x80000002, 0xfffffffd),
                         (0xffffffff, 0xffffffff)):
                with self.subTest(opts=opts, x=x, y=y):
                    out = launch(image, [bytes(8), base, x, y])[0]
                    self.assertEqual(out, pack("Q", [(base + product(x, y)) & mask]))

    def test_share_bases(self):
        im = compile_ir(planes())
        self.assertEqual(im.sass.count("IMAD.WIDE"), 2)
        self.assertEqual(im.sass.count("LDG.E.S16"), 8)
        for n in range(-3, 5):
            if n:
                self.assertIn(f"{n*256:+#x}]", im.sass)
        self.assertNotIn("MOV32I", im.sass)

    def test_binding_boundaries(self):
        im = compile_ir(numeric("add i64 %e, 4", mark=", !sass.bind !0"))
        # A separate i64 multiply may use IMAD.WIDE.U32 as its low
        # product. The address match must preserve both pinned words.
        self.assertFalse(any(i.origin == "IMAD_WIDE" for i in im.allocation.kernel.instructions))
        self.assertIn("R18", im.sass)
        self.assertIn("R19", im.sass)

    def test_displacement_limits(self):
        for offset, folded in [(-2097152, True), (2097151, True),
                               (-2097153, False), (2097152, False)]:
            ir = numeric(f"add i64 %e, {offset}").replace(
                "%r = ptrtoint ptr %p to i64", "%r = load i32, ptr %p").replace(
                    "store i64 %r", "store i32 %r")
            im = compile_ir(ir)
            self.assertEqual(f"{offset*4:+#x}]" in im.sass, folded)
            if not folded:
                self.assertIn("IADD.X", im.sass)

    @GPU
    def test_read_planes(self):
        values = [(j*7319) % 65536 - 32768 for j in range(1024)]
        ref = [t+sum(values[t::128]) for t in range(128)]
        for profile in ("default", "tuned"):
            im = compile_ir(planes(), schedule_mode=profile)
            out = launch(im, [bytes(512), pack("h", values)], block=128)
            self.assertEqual(out[0], pack("i", ref))

    @GPU
    def test_index_wrap(self):
        base = 0x77553311fffffffc
        mask = (1 << 64) - 1
        for index, ext, pre, expected in [
            ("sub i64 128, %e", "sext", "", lambda x: 128 - (x-(1 << 32) if x>>31 else x)),
            ("add i64 257, %e", "zext", "", lambda x: 257+x),
            ("add i64 %e, -257", "zext", "%y = add i32 %x, 257",
             lambda x: ((x+257) & 0xffffffff)-257),
            ("shl i64 %e, 4", "zext", "", lambda x: x*16),
            ("mul i64 %e, -5", "sext", "", lambda x: -5*(x-(1 << 32) if x>>31 else x)),
            ("mul i64 %e, 4294967296", "zext", "", lambda x: x<<32),
        ]:
            im = compile_ir(numeric(index, ext, pre))
            for x in (0, 1, 0x7fffffff, 0x80000002, 0xfffffff0, 0xffffffff):
                with self.subTest(index=index, x=x):
                    out = launch(im, [bytes(8), base, x])[0]
                    self.assertEqual(out, pack("Q", [(base + 4*expected(x)) & mask]))
