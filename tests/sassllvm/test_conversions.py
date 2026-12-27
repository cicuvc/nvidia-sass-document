"""Differential coverage for scalar formats, signedness and rounding."""
import math
import random
import struct
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack


FLOATS = {"half": "e", "float": "f", "double": "d"}
INTS = {8: "b", 16: "h", 32: "i", 64: "q"}
FTZ = "denormal_fpenv(float: preservesign)"
LEGACY = '"denormal-fp-math-f32"="preserve-sign,preserve-sign"'


def cast(src, op, dst, attr=""):
    ir = map_ir(src, f"%r = {op} {src} %x to {dst}", dst)
    return ir.replace("ptr %ys) {", f"ptr %ys) {attr} {{")


def integer_bits(x, fmt):
    """Direct integer-to-IEEE rounding, including 64-bit halfway cases."""
    frac_bits, exp_bits = {"bf": (7, 8), "e": (10, 5), "f": (23, 8), "d": (52, 11)}[fmt]
    sign = int(x < 0) << (frac_bits + exp_bits)
    value = abs(x)
    if not value:
        return 0
    exponent = value.bit_length() - 1
    shift = exponent - frac_bits
    if shift > 0:
        q, r = divmod(value, 1 << shift)
        half = 1 << (shift-1)
        q += r > half or (r == half and q & 1)
        if q == 1 << (frac_bits+1):
            q >>= 1
            exponent += 1
    else:
        q = value << -shift
    bias = (1 << (exp_bits-1)) - 1
    if exponent > bias:
        return sign | (((1 << exp_bits) - 1) << frac_bits)
    return sign | ((exponent + bias) << frac_bits) | (q - (1 << frac_bits))


def readback(image, data, n, size):
    args = [bytes(n*size), data, data]
    out, x, y = launch(image, args, block=n)
    if x != data or y != data:
        raise AssertionError("conversion changed the inputs")
    return out


class Conversions(unittest.TestCase):
    def test_pipe_choices(self):
        for op, prefix in [("sitofp", "S"), ("uitofp", "U")]:
            im = compile_ir(cast("i32", op, "float"))
            self.assertIn(f"I2FP.F32.{prefix}32 ", im.sass)
            inst = next(i for i in im.allocation.kernel.instructions if i.origin == "I2F_WW")
            self.assertEqual(inst.alternatives, (f"I2F.F32.{prefix}32 $0, $1",))

    def test_denormal_attributes(self):
        self.assertEqual(compile_ir(cast("float", "fpext", "double", FTZ)).cubin,
                         compile_ir(cast("float", "fpext", "double", LEGACY)).cubin)
        for attr in [FTZ + " " + LEGACY, "denormal_fpenv(float: dynamic)",
                     '"denormal-fp-math"="positive-zero"']:
            with self.assertRaisesRegex(ValueError, "denormal"):
                compile_ir(cast("half", "fpext", "float", attr))

    @GPU
    def test_integer_to_fp(self):
        for width, c in INTS.items():
            for signed in (True, False):
                lo = -(1 << (width-1)) if signed else 0
                hi = (1 << (width-signed)) - 1
                rng = random.Random(width)
                xs = [lo, hi, 0, 1, lo+1, hi-1] + [rng.randint(lo, hi) for _ in range(32)]
                # Ensure that rounding through an intermediate double is detected.
                for frac in [10, 23, 52]:
                    for power in [frac+1, width-2]:
                        if power <= frac:
                            continue
                        center = (1 << power) + (1 << (power-frac-1))
                        xs.extend(x for x in range(center-1, center+2) if lo <= x <= hi)
                data = pack(c if signed else c.upper(), xs)
                for dst, fmt in FLOATS.items():
                    with self.subTest(width=width, signed=signed, dst=dst):
                        im = compile_ir(cast(f"i{width}", "sitofp" if signed else "uitofp", dst))
                        size = struct.calcsize(fmt)
                        out = readback(im, data, len(xs), size)
                        ref = b"".join(integer_bits(x, fmt).to_bytes(size, "little") for x in xs)
                        self.assertEqual(out, ref)

    @GPU
    def test_fp_to_integer(self):
        for width, c in INTS.items():
            for signed in (True, False):
                for src, fmt in FLOATS.items():
                    with self.subTest(width=width, signed=signed, src=src):
                        im = compile_ir(cast(src, "fptosi" if signed else "fptoui", f"i{width}"))
                        edge = 2**min(width-signed-1, 15 if fmt == "e" else 64)
                        xs = [0., -0., 1.5, 2.5, 3.9375, 0.9995, 0.125, edge, edge*1.5]
                        xs += [-x for x in xs] if signed else [-0.5]
                        data = pack(fmt, xs)
                        vals = struct.unpack(f"<{len(xs)}{fmt}", data)
                        ref = pack(c if signed else c.upper(), [math.trunc(x) for x in vals])
                        self.assertEqual(readback(im, data, len(xs), width//8), ref)

    @GPU
    def test_fp_format(self):
        for src, c in FLOATS.items():
            for dst, d in FLOATS.items():
                if src == dst:
                    continue
                for attr in ("", FTZ):
                    with self.subTest(src=src, dst=dst, attr=attr):
                        widen = struct.calcsize(c) < struct.calcsize(d)
                        im = compile_ir(cast(src, "fpext" if widen else "fptrunc", dst, attr))
                        xs = [0., -0., -1., 1., 1.+2**-11, 1.+3*2**-11,
                              1.+2**-24, -1.-3*2**-24, 65504., 2**-14,
                              2**-20, -(2**-24), math.inf, -math.inf]
                        if src != "half":
                            xs += [2**-128, -(2**-149), 2**-126]
                        data = pack(c, xs)
                        vals = struct.unpack(f"<{len(xs)}{c}", data)
                        if attr:
                            vals = [math.copysign(0., x) if abs(x) < 2**-126 else x for x in vals]
                        self.assertEqual(readback(im, data, len(xs), struct.calcsize(d)), pack(d, vals))

    @GPU
    def test_predicate_float(self):
        for mode in ("sitofp", "uitofp"):
            im = compile_ir(map_ir("i32", f"""
                %cond = trunc i32 %x to i1
                %r = {mode} i1 %cond to float""", "float"))
            self.assertEqual(readback(im, pack("I", [0, 1]), 2, 4),
                             pack("f", [0, -1 if mode == "sitofp" else 1]))
