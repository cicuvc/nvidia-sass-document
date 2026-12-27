"""Within-thread vector reduction shapes and a multiwarp FP32 softmax."""
from functools import reduce
import math
import operator
import random
import struct
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack
from test_vector import vector

INT = ("add", "mul", "smin", "smax", "umin", "umax", "and", "or", "xor")
FLOAT = ("fadd", "fmul", "fmin", "fmax", "fminimum", "fmaximum")
SOFTMAX = (EXAMPLES / "softmax128.ll").read_text()


def reduction(n, op, *, reassoc=False):
    ty = "float" if op in FLOAT else "i32"
    suffix = "f32" if op in FLOAT else "i32"
    vec = f"<{n} x {ty}>"
    name = f"llvm.vector.reduce.{op}.v{n}{suffix}"
    acc = op in ("fadd", "fmul")
    sig, arg = ("float, ", "float 2.0, ") if acc else ("", "")
    decl = f"declare {ty} @{name}({sig}{vec})"
    flags = "reassoc " if reassoc else ""
    return vector(vec, f"%r = call {flags}{ty} @{name}({arg}{vec} %x)", ty, decl)


def single(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


class Reductions(unittest.TestCase):
    def test_shapes(self):
        for n in (2, 4):
            for op in INT + FLOAT:
                with self.subTest(n=n, op=op):
                    image = compile_ir(reduction(n, op))
                    self.assertIn(f"LDG.E.{32*n} ", image.sass)
                    self.assertIn("STG.E ", image.sass)
                    self.assertNotIn("BRA ", image.sass)

    def test_order(self):
        for op in ("fadd", "fmul"):
            opcode = op.upper()
            seq, tree = [[i for i in select_ir(reduction(4, op, reassoc=r)).instructions
                          if i.origin == opcode] for r in (False, True)]
            self.assertEqual(len(seq), 4)
            self.assertTrue(all(a.defs[0] in b.uses for a, b in zip(seq, seq[1:])))
            self.assertNotIn(tree[0].defs[0], tree[1].uses)
            self.assertEqual(set(tree[2].uses), {tree[0].defs[0], tree[1].defs[0]})

    def test_softmax_operations(self):
        im = compile_ir(SOFTMAX)
        self.assertEqual(im.sass.count("LDG.E.128"), 1)
        self.assertEqual(im.sass.count("STG.E.128"), 1)
        self.assertEqual(im.sass.count("SHFL.BFLY"), 10)
        self.assertEqual(im.sass.count("MUFU.EX2"), 4)
        self.assertEqual(im.sass.count("MUFU.RCP"), 1)

    @GPU
    def test_ints(self):
        ops = {"add": operator.add, "mul": operator.mul, "smin": min, "smax": max,
               "umin": min, "umax": max, "and": operator.and_, "or": operator.or_,
               "xor": operator.xor}
        rng = random.Random(82)
        for n in (2, 4):
            data = rng.randbytes(256*4*n)
            for op, fn in ops.items():
                with self.subTest(n=n, op=op):
                    fmt = "i" if op.startswith("s") else "I"
                    ref = [reduce(fn, row) & 0xffffffff
                           for row in struct.iter_unpack("<" + str(n) + fmt, data)]
                    img = compile_ir(reduction(n, op), schedule_mode="tuned")
                    out = launch(img, [bytes(1024), data, data], block=256)[0]
                    self.assertEqual(out, pack("I", ref))

    @GPU
    def test_floats(self):
        rng = random.Random(105)
        for n in (2, 4):
            rows = [[single(rng.uniform(-200, 200)) for _ in range(n)] for _ in range(255)]
            rows.append([1e10, -1e10, 2., 3.][:n])
            data = pack("f", [v for row in rows for v in row])
            for op in FLOAT:
                with self.subTest(n=n, op=op):
                    if op in ("fmul", "fadd"):
                        fn = operator.mul if op == "fmul" else operator.add
                        ref = [reduce(lambda x, y: single(fn(x, y)), row, 2.) for row in rows]
                    else:
                        ref = [(min if "min" in op else max)(row) for row in rows]
                    img = compile_ir(reduction(n, op), schedule_mode="tuned")
                    out = launch(img, [bytes(1024), data, data], block=256)[0]
                    self.assertEqual(out, pack("f", ref))

    @GPU
    def test_rows(self):
        rng = random.Random(212)
        rows = [[single(rng.uniform(-scale, scale)) for _ in range(128)]
                for scale in (1, 10, 35, 500, 1e6) for _ in range(50)]
        rows.extend([[z]*128 for z in (0., 3., -100., 1e30)])
        rows.extend([[1e30] + [-1e30]*127, [-1e30, 1e30]*64])
        data = pack("f", [x for row in rows for x in row])
        golden = []
        for row in rows:
            peak = max(row)
            weights = [math.exp(x-peak) for x in row]
            total = math.fsum(weights)
            golden.extend(x/total for x in weights)
        for mode in ("default", "tuned"):
            for block in (32, 128, 512):
                with self.subTest(mode=mode, block=block):
                    im = compile_ir(SOFTMAX, schedule_mode=mode, uniform=block == 512)
                    out = launch(im, [bytes(len(data)), data],
                                 grid=len(rows)*32//block, block=block)[0]
                    got = struct.unpack(f"<{len(golden)}f", out)
                    self.assertTrue(all(0 <= x <= 1 for x in got))
                    self.assertLess(max(abs(x-y) for x, y in zip(got, golden)), 5e-7)
                    self.assertLess(max(abs(1 - sum(got[i:i+128]))
                                        for i in range(0, len(got), 128)), 5e-7)


if __name__ == "__main__":
    unittest.main()
