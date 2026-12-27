"""Encodable halves, crossing shifts and high-word carry from literals."""
import operator
import os
import random
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import GPU, launch, map_ir, pack

MASK = (1 << 64) - 1


def data():
    rng = random.Random(20261228)
    return [0, 1, MASK, MASK-1, MASK >> 1, 1 << 63, 1 << 32, 0xffffffff,
            *(rng.getrandbits(64) for _ in range(120))]


class WideImmediates(unittest.TestCase):
    def test_eliminate_constants(self):
        for op in ("add", "sub", "mul", "xor", "or", "and"):
            for constant in (0x12345678aabbccdd, 0xffffffff00000000):
                ir = map_ir("i64", f"%r = {op} i64 %x, {constant}")
                with self.subTest(op=op, c=constant):
                    self.assertNotIn("MOV32I", compile_ir(ir).sass)

    def test_shift_lifetime(self):
        for op in ("shl", "lshr", "ashr"):
            k = select_ir(map_ir("i64", f"%r = {op} i64 %x, 32"))
            shift, = (i for i in k.instructions if i.origin in ("SHL64", "SHR64", "ASR64"))
            self.assertFalse(shift.early)
            self.assertEqual(len(shift.uses), 1)

    def test_fp_literal_width(self):
        for constant, materialized in (("1.5", False), ("0x3FF8000000000001", True)):
            ir = map_ir("double", f"%r = fsub double %x, {constant}")
            sass = compile_ir(ir).sass
            self.assertEqual("MOV32I" in sass, materialized)
            if not materialized:
                self.assertIn("0fBFF80000", sass)

    def check(self, ir, ref, mode="tuned"):
        xs = data()
        image = compile_ir(ir, schedule_mode=mode)
        out = launch(image, [bytes(8*len(xs)), pack("Q", xs), bytes(8*len(xs))], block=len(xs))[0]
        self.assertEqual(out, pack("Q", [ref(x) & MASK for x in xs]))

    @GPU
    def test_cross_word_shifts(self):
        counts = range(64) if os.getenv("SASSLLVM_STRESS") == "1" else (0, 1, 19, 31, 32, 33, 63)
        ops = {"shl": operator.lshift, "lshr": operator.rshift,
               "ashr": lambda a, b: (a-(1 << 64) if a >> 63 else a) >> b}
        for name, op in ops.items():
            for shift in counts:
                with self.subTest(op=name, shift=shift):
                    self.check(map_ir("i64", f"%r = {name} i64 %x, {shift}"),
                               lambda x: op(x, shift))

    @GPU
    def test_integer_constants(self):
        ops = {"add": operator.add, "sub": operator.sub, "mul": operator.mul,
               "or": operator.or_, "xor": operator.xor, "and": operator.and_}
        for name, op in ops.items():
            for c in (1, 1 << 32, 0x12345678aabbccdd, 0xffffffff00000000, MASK):
                with self.subTest(op=name, c=c):
                    self.check(map_ir("i64", f"%r = {name} i64 %x, {c}"), lambda x: op(x, c))

    @GPU
    def test_lut_word_reindex(self):
        c = 0x66666666ffffffff
        body = f"%u = or i64 %x, {c}\n%r = xor i64 %u, %y"
        ir = map_ir("i64", body)
        k = select_ir(ir)
        lut, = (i for i in k.instructions if i.origin == "LUT3_64")
        self.assertEqual(len(lut.uses), 2)
        self.assertEqual(len(lut.alternatives), 1)
        self.check(ir, lambda x: x | c)
        body = f"%u = or i64 %x, {c}\n%r = xor i64 %u, %x"
        self.check(map_ir("i64", body), lambda x: (x | c) ^ x)

    @GPU
    def test_fma_literal_slots(self):
        xs = [x * 1.25 for x in range(-64, 64)]
        ys = [x * 2.0 + 1.0 for x in xs]
        decl = "declare double @llvm.fma.f64(double, double, double)"
        for args, ref in [
            ("double %x, double 1.5, double %y", lambda x, y: x * 1.5 + y),
            ("double %x, double %y, double 1.5", lambda x, y: x * y + 1.5),
        ]:
            ir = map_ir("double", f"%r = call double @llvm.fma.f64({args})", decls=decl)
            image = compile_ir(ir)
            self.assertIn("0f3FF80000", image.sass)
            out = launch(image, [bytes(1024), pack("d", xs), pack("d", ys)], block=128)[0]
            self.assertEqual(out, pack("d", [ref(x, y) for x, y in zip(xs, ys)]))


if __name__ == "__main__":
    unittest.main()
