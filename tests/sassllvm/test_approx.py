"""Explicit approximate functions, FTZ isolation and subnormal scaling."""
import math
import random
import struct
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack
from test_floatops import FTZ, bits, source, value


def approx(op, ftz=False, function_ftz=False):
    name = "llvm.nvvm." + op + ".approx" + (".ftz" if ftz else "")
    name += ".f32" if op == "ex2" else ".f"
    sig, args = ("float, float", "float %x, float %y") if op == "div" else ("float", "float %x")
    ir = map_ir("float", f"%r = call float @{name}({args})", decls=f"declare float @{name}({sig})")
    if function_ftz:
        ir = ir.replace("ptr %ys) {", "ptr %ys) " + FTZ + " {")
    return ir


def reference(op, x, ftz):
    if ftz and abs(x) < 2**-126:
        x = math.copysign(0.0, x)
    if op == "ex2":
        r = 2**x if x < 128 else math.inf
    elif op == "rcp":
        r = 1/x if x else math.copysign(math.inf, x)
    elif op == "tanh":
        r = math.tanh(x)
    elif x < 0:
        return math.nan
    elif op == "lg2":
        r = math.log2(x) if x else -math.inf
    elif op == "sqrt":
        r = math.sqrt(x)
    else:
        r = 1/math.sqrt(x) if x else math.copysign(math.inf, x)
    if ftz and abs(r) < 2**-126:
        return math.copysign(0.0, r)
    return r


class Approximate(unittest.TestCase):
    def test_explicit_permission(self):
        for name, mnemonic in (("sqrt", "SQRT"), ("log2", "LG2"), ("exp2", "EX2"),
                               ("tanh", "TANH")):
            ir = source("float", name, ftz=True)
            with self.subTest(name=name):
                fast = compile_ir(ir.replace("call float", "call afn float"))
                self.assertIn(f"MUFU.{mnemonic} ", fast.sass)
                self.assertEqual(fast.sass.count("MUFU."), 1)
                if name == "sqrt":
                    self.assertIn("FFMA", compile_ir(ir).sass)
                    self.assertNotIn("FFMA", fast.sass)
                else:
                    with self.assertRaises(ValueError):
                        compile_ir(ir)

    @GPU
    def test_modes(self):
        rng = random.Random(78)
        words = [0, 1 << 31, 1, 0x80000001, 0x007fffff, 0x807fffff, 0x00800000,
                 0x7f7fffff, 0x7f800000, 0xff800000, 0x7fc00742]
        words += [bits("float", x) for x in (-150, -149, -148.5, -127, -126, -0.5, 1, 1.5, 127)]
        words += [rng.getrandbits(23) for _ in range(64)]
        words += [rng.getrandbits(32) for _ in range(128)]
        for op in ("sqrt", "rsqrt", "lg2", "ex2", "rcp", "tanh"):
            for ftz in (True, False):
                if not ftz and op == "rcp":
                    continue
                # Explicit NVVM denormal handling wins over a contrary
                # function-wide denormal mode. Generic tanh uses that mode.
                ir = (source("float", op, ftz=ftz).replace("call float", "call afn float")
                      if op == "tanh" else approx(op, ftz, function_ftz=not ftz))
                for schedule in ("default", "tuned"):
                    image = compile_ir(ir, schedule_mode=schedule)
                    n = len(words)
                    out = launch(image, [bytes(n*4), pack("I", words), bytes(n*4)], block=n)[0]
                    for w, (got,) in zip(words, struct.iter_unpack("<f", out)):
                        x = value("float", w)
                        want = math.nan if math.isnan(x) else reference(op, x, ftz)
                        info = (op, ftz, schedule, hex(w), got, want)
                        if math.isnan(want):
                            self.assertTrue(math.isnan(got), info)
                        elif want == 0 or math.isinf(want):
                            self.assertEqual(bits("float", got), bits("float", want), info)
                        else:
                            self.assertTrue(math.isclose(got, want, rel_tol=2e-5,
                                                         abs_tol=2**-149), info)

    @GPU
    def test_approx_division(self):
        x = [1.0, -1.0, 3.0, 2.0**-130]
        y = [2.0, -4.0, 0.5, 2.0]
        im = compile_ir(approx("div", True))
        self.assertIn("FMUL.FTZ", im.sass)
        self.assertIn("MUFU.RCP", im.sass)
        out = launch(im, [bytes(16), pack("f", x), pack("f", y)], block=4)[0]
        self.assertEqual(out, pack("f", (0.5, 0.25, 6.0, 0.0)))


if __name__ == "__main__":
    unittest.main()
