"""Quotient and remainder at every supported scalar width."""
import os
import random
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import GPU, TID, launch, map_ir, pack


def divide(w, signed, divisor=None):
    ty = f"i{w}"
    sign = "s" if signed else "u"
    d = divisor if divisor is not None else "%y"
    return map_ir(ty, f"""
      %r = {sign}div {ty} %x, {d}
      %rem = {sign}rem {ty} %x, {d}
      %other = getelementptr {ty}, ptr %dst, i32 256
      store {ty} %rem, ptr %other, align {w//8}
    """)


def vectors(w, signed, divisor, seed):
    mask = (1 << w)-1
    sign = 1 << (w-1)
    rng = random.Random(seed)
    values = (0, 1, 2, 3, 7, 8, sign, sign+1, sign-1, mask-1, mask, mask//3,
              (1 << (w//2))-1, 1 << (w//2))
    inputs = [(x, y) for x in values for y in values]
    inputs += [(rng.getrandbits(w), rng.getrandbits(w)) for _ in range(256-len(inputs))]
    xs, ys, qs, rs = [], [], [], []
    for x, y in inputs:
        y = (divisor & mask) if divisor is not None else (y or 1)
        if signed and x == sign and y == mask:
            x += 1  # LLVM signed division overflow is undefined.
        xs.append(x)
        ys.append(y)
        if signed:
            if x & sign:
                x -= 2*sign
            if y & sign:
                y -= 2*sign
        q = abs(x)//abs(y)
        if (x < 0) != (y < 0):
            q = -q
        qs.append(q & mask)
        rs.append((x-q*y) & mask)
    return xs, ys, qs+rs


class Division(unittest.TestCase):
    def test_constant_selection(self):
        for signed in (False, True):
            by7 = compile_ir(divide(32, signed, 7)).sass
            self.assertEqual(by7.count("IMAD.HI"), 1)
            self.assertNotIn("BRA ", by7)
            by8 = compile_ir(divide(32, signed, 8)).sass
            self.assertNotIn("IMAD.HI", by8)
            self.assertNotIn("BRA ", by8)
        self.assertIn("IMAD.WIDE.U32", compile_ir(divide(64, False, 19)).sass)
        self.assertNotIn("MOV32I", compile_ir(map_ir("i32", "%r = udiv i32 %x, 7")).sass)

    def test_freeze(self):
        for ty in ("i8", "i16", "i32", "i64"):
            ir = f"define void @k(ptr %d) {{ %v = freeze {ty} poison store {ty} %v, ptr %d ret void }}"
            self.assertIn("0x0", compile_ir(ir).sass)

    def test_one_variable_loop(self):
        for w in (8, 16, 32, 64):
            for signed in (True, False):
                with self.subTest(w=w, signed=signed):
                    k = select_ir(divide(w, signed))
                    self.assertEqual(sum(b.id in b.successors for b in k.blocks), 1)

    def test_binding_in_loop_continuation(self):
        ir = divide(32, False).replace("udiv i32 %x, %y", "udiv i32 %x, %y, !sass.bind !0")
        image = compile_ir(ir + '\n!0 = !{!"R17"}')
        self.assertRegex(image.sass, r"STG.E [^;]+, R17;")

    @GPU
    def test_gpu(self):
        for w, fmt in ((8, "B"), (16, "H"), (32, "I"), (64, "Q")):
            for signed in (False, True):
                divisors = [None, 1, 2, 3, 7, 14, 29, (1 << (w-1))-1, 1 << (w-1), -1, -13, -16]
                for d in divisors:
                    with self.subTest(w=w, signed=signed, divisor=d):
                        im = compile_ir(divide(w, signed, d), schedule_mode="tuned")
                        xs, ys, want = vectors(w, signed, d, w*1000+(d or 0))
                        got = launch(im, [bytes(w*64), pack(fmt, xs), pack(fmt, ys)], block=256)[0]
                        self.assertEqual(got, pack(fmt, want))

    @GPU
    @unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "set SASSLLVM_STRESS=1")
    def test_all_defined_byte_pairs(self):
        for signed in (False, True):
            ir = divide(8, signed).replace(TID, TID+'\ndeclare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()')
            ir = ir.replace("%i = zext i32 %t to i64", """
                %cta = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
                %base = mul i32 %cta, 256
                %uid = add i32 %base, %t
                %i = zext i32 %uid to i64""").replace("ptr %dst, i32 256", "ptr %dst, i32 65536")
            xs, ys, quotients, remainders = (bytearray() for _ in range(4))
            for i in range(65536):
                x, y = i >> 8, (i & 255) or 1
                if signed and (x, y) == (128, 255):
                    y = 1
                xs.append(x)
                ys.append(y)
                if signed:
                    x = x-256 if x >= 128 else x
                    y = y-256 if y >= 128 else y
                q = int(x/y)
                quotients.append(q & 255)
                remainders.append((x-y*q) & 255)
            for mode in ("default", "tuned"):
                image = compile_ir(ir, schedule_mode=mode)
                values = launch(image, [bytes(131072), bytes(xs), bytes(ys)], grid=256, block=256)
                self.assertEqual(values[0], quotients+remainders)
