"""Byte and halfword IR values occupy the low bits of a complete GPR."""
import random
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, map_ir, pack


def signed(x, bits):
    top = 1 << (bits-1)
    return (x & (top-1)) - (x & top)


def inputs(bits):
    rng = random.Random(bits)
    mask = (1 << bits) - 1
    xs = [0, 1, mask, mask//2, mask//2+1] + [rng.getrandbits(bits) for _ in range(251)]
    ys = [mask, mask//2, mask, mask//2+1, 0] + [rng.getrandbits(bits) for _ in range(251)]
    if bits == 8:
        xs = list(range(256))
    return xs, ys


def exchange(bits):
    # Keep block and address arithmetic in i32 while exchanging subwords.
    ty = f"i{bits}"
    src = (EXAMPLES / "shared.ll").read_text().replace("[128 x i32]", f"[128 x {ty}]")
    src = src.replace("%v = add i32 %x, %t", f"%v = trunc i32 %t to {ty}\n  %n = add {ty} %x, %v")
    src = src.replace("store i32 %v", f"store {ty} %n")
    src = src.replace("getelementptr i32,", f"getelementptr {ty},", 3)
    src = src.replace("load i32", f"load {ty}").replace("align 4", f"align {bits//8}")
    src = src.replace("store i32 %r,", f"%w = sext {ty} %r to i32\n  store i32 %w,")
    return src.replace("ptr %d, align " + str(bits//8), "ptr %d, align 4")


class Subword(unittest.TestCase):
    def test_extending_load(self):
        for bits in (8, 16):
            ty = f"i{bits}"
            for ext, suffix in (("sext", "S"), ("zext", "U")):
                im = compile_ir(map_ir(ty, f"%r = {ext} {ty} %x to i32", "i32"))
                self.assertIn(f"LDG.E.{suffix}{bits} ", im.sass)
                self.assertNotIn("SGXT", im.sass)
                self.assertTrue(all(reg.width >= 1 for reg in im.allocation.kernel.regs.values()))

    @GPU
    def test_wide_extensions(self):
        for bits, code in ((8, "B"), (16, "H")):
            ty = f"i{bits}"
            xs, ys = inputs(bits)
            for ext in ("sext", "zext"):
                for width, result in ((32, "i"), (64, "q")):
                    with self.subTest(bits=bits, ext=ext, width=width):
                        ir = map_ir(ty, f"%r = {ext} {ty} %x to i{width}", f"i{width}")
                        im = compile_ir(ir, schedule_mode="tuned")
                        expected = pack(result, [signed(x, bits) if ext == "sext" else x for x in xs])
                        args = [bytes(len(expected)), pack(code, xs), pack(code, ys)]
                        self.assertEqual(launch(im, args, block=256)[0], expected)

    @GPU
    def test_upper_bits_irrelevant(self):
        for bits, code in ((8, "B"), (16, "H")):
            ty = f"i{bits}"
            xs, ys = inputs(bits)
            limit = (1 << bits) - 1
            body = f"""
                %p = mul {ty} %x, %y
                %k = sub {ty} %p, 7
                %z = add {ty} %k, %y
                %m = and {ty} %y, {bits-1}
                %s = ashr {ty} %z, %m
                %u = lshr {ty} %z, %m
                %l = shl {ty} %z, %m
                %b = icmp slt {ty} %z, %y
                %a = icmp ult {ty} %z, %x
                %w = xor i1 %b, %a
                %v = select i1 %w, {ty} %s, {ty} %u
                %r = xor {ty} %v, %l
            """
            expected = []
            for x, y in zip(xs, ys):
                z = (x*y-7+y) & limit
                m = y & (bits-1)
                cond = (signed(z, bits) < signed(y, bits)) != (z < x)
                shifted = (signed(z, bits) if cond else z) >> m
                expected.append((shifted ^ (z << m)) & limit)
            for reorder in (True, False):
                with self.subTest(bits=bits, reorder=reorder):
                    im = compile_ir(map_ir(ty, body), reorder=reorder)
                    self.assertIn(f"STG.E.U{bits}", im.sass)
                    out = pack(code, expected)
                    args = [bytes(len(out)), pack(code, xs), pack(code, ys)]
                    self.assertEqual(launch(im, args, block=256)[0], out)

    @GPU
    def test_subword_argument_packing(self):
        ir = """
        define void @small(ptr %out, i8 %a, i8 %b, i16 %c, i32 %d) {
          %x = sext i8 %a to i16
          %y = zext i8 %b to i16
          %z = add i16 %x, %y
          %v = call i16 asm sideeffect "IADD $0, PT, $1, $2;", "=h,h,h"(i16 %z, i16 %c)
          %w = sext i16 %v to i32
          %r = add i32 %w, %d
          store i32 %r, ptr %out
          ret void
        }
        """
        for constraints in ("=h,h,h", "={R8},{R12},h"):
            im = compile_ir(ir.replace("=h,h,h", constraints))
            self.assertIn("LDC.U8", im.sass)
            self.assertIn("LDC.U16", im.sass)
            for a, b, c, d in [(255, 128, 0x7fff, 1024), (128, 255, 65535, 4096), (1, 2, 3, 4)]:
                out = launch(im, [bytes(4), a, b, c, d])[0]
                self.assertEqual(out, pack("i", [signed(signed(a, 8)+b+c, 16)+d]))

    @GPU
    def test_shared_exchange(self):
        for bits, code in ((8, "B"), (16, "H")):
            xs, _ = inputs(bits)
            expected = [signed(xs[t ^ 127] + ((t ^ 127) % 128), bits) for t in range(256)]
            im = compile_ir(exchange(bits))
            self.assertIn(f"STS.U{bits}", im.sass)
            self.assertIn(f"LDS.S{bits}", im.sass)
            out = launch(im, [bytes(1024), pack(code, xs)], block=128, grid=2)[0]
            self.assertEqual(out, pack("i", expected))
