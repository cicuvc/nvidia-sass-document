"""Reciprocal and square root, testing endpoint classes and final rounding."""
import math
import os
import random
import struct
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack, TID
from test_floatops import FORMATS, bits, value, inputs, source, FTZ
from test_half import bf16


def kernel(ty, op, pair=False, ftz=False, grid=False):
    kind = (f"<2 x {ty}>" if pair else ty)
    if op == "sqrt":
        ir = source(ty, "sqrt", pair=pair, ftz=ftz)
    else:
        ir = map_ir(kind, f"%r = fdiv {kind} %x, %y")
        if ftz:
            ir = ir.replace("ptr %ys) {", "ptr %ys) " + FTZ + " {")
    if grid:
        ir = ir.replace(TID, TID+'\ndeclare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()')
        ir = ir.replace("%i = zext i32 %t to i64", """
        %c = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
        %start = mul i32 %c, 256
        %id = add i32 %start, %t
        %i = zext i32 %id to i64""")
    return ir


def reference(ty, op, x, y, ftz):
    def flush(a):
        return a & (1 << 31) if ftz and (a & 0x7fffffff) < 0x800000 else a
    a, b = value(ty, flush(x)), value(ty, flush(y))
    if op == "sqrt":
        if a < 0.0:
            return None
        result = math.sqrt(a)
    elif b == 0.0:
        if a == 0.0 or math.isnan(a):
            return None
        result = math.copysign(math.inf, math.copysign(1.0, a)*b)
    else:
        result = a / b
    if math.isnan(result):
        return None
    try:
        encoded = bits(ty, bf16(result) if ty == "bfloat" else result)
    except OverflowError:
        encoded = bits(ty, math.copysign(math.inf, result))
    return flush(encoded)


def compare(test, image, ty, op, xs, ys, *, pair=False, ftz=False, grid=False):
    _, fmt, _, mant = FORMATS[ty]
    n = len(xs)
    args = [bytes(struct.calcsize(fmt)*n), pack(fmt, xs), pack(fmt, ys)]
    block = 256 if grid else n//(1+pair)
    raw = launch(image, args, block=block, grid=n//256 if grid else 1)[0]
    for x, y, got in zip(xs, ys, struct.unpack(f"<{n}{fmt}", raw)):
        want = reference(ty, op, x, y, ftz)
        if want is None:
            test.assertTrue(math.isnan(value(ty, got)) and got & (1 << (mant-1)),
                            (ty, op, hex(x), hex(y), hex(got)))
        elif got != want:
            test.fail(f"{ty} {op} {x:#x} {y:#x} got {got:#x} expected {want:#x}")


class Refine(unittest.TestCase):
    def test_forms(self):
        for ty in ("half", "bfloat", "float"):
            for op in ("fdiv", "sqrt"):
                im = compile_ir(kernel(ty, op))
                if ty == "float" and op == "sqrt":
                    self.assertIn("MUFU.SQRT ", im.sass)
                    self.assertIn("FFMA ", im.sass)
                    self.assertNotIn("DFMA ", im.sass)
                else:
                    self.assertIn("MUFU." + ("RCP64H" if op == "fdiv" else "RSQ64H"), im.sass)
                    self.assertIn("DFMA ", im.sass)
                if ty == "float" and op == "fdiv":
                    self.assertIn("IMNMX.U32 ", im.sass)
                    self.assertEqual(im.sass.count("BRA "), 1)
                im.machine.verify_schedule()

    def test_double_significand_refinement(self):
        for op in ("fdiv", "sqrt"):
            for order in ("source", "default", "pressure", "reuse"):
                with self.subTest(op=op, order=order):
                    im = compile_ir(kernel("double", op), order_strategy=order)
                    self.assertFalse(im.allocation.predicate_spills)
                    expected = "RCP64H" if op == "fdiv" else "RSQ64H"
                    self.assertEqual(im.sass.count("MUFU." + expected), 1)
                    self.assertIn("DFMA ", im.sass)
                    self.assertNotIn("BRA ", im.sass)
                    im.machine.verify_schedule()

    @GPU
    def test_mixed_division_and_midpoints(self):
        # Measure distances to odd multiples of half an ULP using integers.
        # Interleave near-midpoint quotients with lanes outside the fast range.
        rng = random.Random(120)
        samples = []
        for _ in range(65536):
            a, b = (0x800000 | rng.getrandbits(23) for _ in range(2))
            units = a << (24 if a >= b else 25)
            samples.append((abs(units % (2*b) - b), a, b))
        xs, ys = [], []
        for i, (_, a, b) in enumerate(sorted(samples)[:256]):
            x = (a + 0x3f000000) ^ ((i & 1) << 31)
            y = (b + 0x3f000000) ^ ((i & 2) << 30)
            xs.extend([x, x, i, x])
            ys.extend([y, 0, y, y ^ 0x80000000])
        for ftz in (False, True):
            ir = kernel("float", "fdiv", ftz=ftz)
            for mode in ("default", "tuned"):
                image = compile_ir(ir, schedule_mode=mode)
                self.assertIn("MUFU.RCP ", image.sass)
                self.assertIn("MUFU.RCP64H ", image.sass)
                self.assertIn("BRA ", image.sass)
                compare(self, image, "float", "fdiv", xs, ys, ftz=ftz)

    @GPU
    def test_subnormal_ties(self):
        for ty in FORMATS:
            sign = bits(ty, -0.0)
            smallest = 1 << FORMATS[ty][3]
            # Division by two puts each odd significand exactly halfway.
            xs = list(range(128)) + [smallest-i for i in range(1, 129)]
            xs += [smallest+i for i in range(128)] + [2*smallest-i for i in range(1, 129)]
            xs += [sign | x for x in xs]
            ys = [bits(ty, 2.0)]*len(xs)
            im = compile_ir(kernel(ty, "fdiv"))
            compare(self, im, ty, "fdiv", xs, ys)

    @GPU
    def test_edges(self):
        for ty in FORMATS:
            xs, ys = inputs(ty)
            for op in ("fdiv", "sqrt"):
                modes = [(False, False)]
                if ty != "double":
                    modes.append((True, False))
                if ty == "float":
                    modes.append((False, True))
                for pair, ftz in modes:
                    with self.subTest(ty=ty, op=op, pair=pair, ftz=ftz):
                        im = compile_ir(kernel(ty, op, pair, ftz), schedule_mode="tuned")
                        compare(self, im, ty, op, xs, ys, pair=pair, ftz=ftz)

    @GPU
    @unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "set SASSLLVM_STRESS=1")
    def test_stress(self):
        rng = random.Random(11235)
        for ty in FORMATS:
            w = struct.calcsize(FORMATS[ty][1])*8
            xs = list(range(65536)) if w == 16 else [rng.getrandbits(w) for _ in range(65536)]
            ys = [rng.getrandbits(w) for _ in range(len(xs))]
            for op in ("sqrt", "fdiv"):
                with self.subTest(ty=ty, op=op):
                    image = compile_ir(kernel(ty, op, grid=True), schedule_mode="tuned")
                    compare(self, image, ty, op, xs, ys, grid=True)
