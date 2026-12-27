"""Scalarized predicate masks and fixed vectors beyond native tuple widths."""
from functools import reduce
import operator
import random
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, pack
from test_reduction import FLOAT, INT, reduction, single
from test_vector import vector


def minimum(n, ty):
    vec = f"<{n} x {ty}>"
    cmp = "icmp ult" if ty.startswith("i") else "fcmp olt"
    return vector(vec, f"""
      %mask = {cmp} {vec} %x, %y
      %r = select <{n} x i1> %mask, {vec} %x, {vec} %y
    """)


def mask_reduction(n, op):
    data, pred = f"<{n} x i32>", f"<{n} x i1>"
    fn = f"@llvm.vector.reduce.{op}.v{n}i1"
    return vector(data, f"""
      %p = icmp slt {data} %x, %y
      %b = call i1 {fn}({pred} %p)
      %r = zext i1 %b to i32
    """, "i32", f"declare i1 {fn}({pred})")


class Scalarize(unittest.TestCase):
    def test_shape(self):
        for n in (4, 8, 16):
            ir = minimum(n, "i32")
            for attrs in ("", "noinline optnone"):
                im = compile_ir(ir.replace("%ys) {", "%ys) " + attrs + " {"))
                self.assertEqual(im.sass.count("LDG.E.128"), n//2)
                self.assertEqual(im.sass.count("STG.E.128"), n//4)
        # LLVM uses four-word allocation stride for <3 x i32>, but
        # only the first three words may be read or written.
        im = compile_ir(minimum(3, "i32"))
        self.assertNotIn(".128 ", im.sass)
        self.assertEqual(im.sass.count("STG.E.64 "), 1)
        self.assertEqual(im.sass.count("STG.E "), 1)

    def test_reduction_shapes(self):
        for n in (3, 8):
            for op in INT + FLOAT:
                with self.subTest(n=n, op=op):
                    im = compile_ir(reduction(n, op))
                    self.assertNotIn("BRA ", im.sass)

    @GPU
    def test_vectors(self):
        rng = random.Random(161)
        for n in (3, 4, 8, 16):
            for ty, fmt in (("i8", "B"), ("i16", "H"), ("i32", "I"), ("i64", "Q"),
                            ("float", "f"), ("double", "d"), ("half", "e")):
                with self.subTest(width=n, ty=ty):
                    stride = 4 if n == 3 else n
                    cases = [[rng.randrange(256) for _ in range(stride*64)] for _ in range(2)]
                    x, y = cases
                    gold = [min(a, b) if j % stride < n else 251 for j, (a, b) in enumerate(zip(x, y))]
                    args = [pack(fmt, [251]*len(x)), pack(fmt, x), pack(fmt, y)]
                    im = compile_ir(minimum(n, ty), schedule_mode="tuned")
                    self.assertEqual(launch(im, args, block=64)[0], pack(fmt, gold))

    @GPU
    def test_predicate_reductions(self):
        rng = random.Random(4512)
        for n in (2, 4, 8):
            xs = [rng.randrange(-10, 10) for _ in range(128*n)]
            ys = [rng.randrange(-10, 10) for _ in xs]
            for op, fn in (("and", operator.and_), ("or", operator.or_), ("xor", operator.xor)):
                with self.subTest(n=n, op=op):
                    expected = [reduce(fn, [xs[j] < ys[j] for j in range(k, k+n)])
                                for k in range(0, len(xs), n)]
                    im = compile_ir(mask_reduction(n, op))
                    out = launch(im, [bytes(512), pack("i", xs), pack("i", ys)], block=128)
                    self.assertEqual(out[0], pack("I", expected))

    @GPU
    def test_ordered_float_sum(self):
        rows = [[1e20, -1e20, t, 1, 2, 3, 4, 5] for t in range(128)]
        data = pack("f", [v for row in rows for v in row])
        expected = [reduce(lambda x, y: single(x + single(y)), row, 2.) for row in rows]
        im = compile_ir(reduction(8, "fadd"))
        self.assertEqual(launch(im, [bytes(512), data, data], block=128)[0], pack("f", expected))
