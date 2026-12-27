"""Signed zero, sNaN/qNaN, subnormal inputs and half-way rounding."""
import math
import random
import struct
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack
from test_conversions import FTZ

FORMATS = {
    "half": ("f16", "H", "e", 10),
    "bfloat": ("bf16", "H", "f", 7),
    "float": ("f32", "I", "f", 23),
    "double": ("f64", "Q", "d", 52),
}
MINMAX = ("minnum", "maxnum", "minimum", "maximum", "minimumnum", "maximumnum")
ROUNDS = ("floor", "ceil", "trunc", "rint", "nearbyint", "roundeven")


def source(ty, op, *, pair=False, ftz=False):
    name = ("v2" if pair else "") + FORMATS[ty][0]
    kind = f"<2 x {ty}>" if pair else ty
    intrinsic = f"llvm.{op}.{name}"
    binary = op in MINMAX or op == "copysign"
    args = f"{kind} %x" + (f", {kind} %y" if binary else "")
    sig = f"{kind}, {kind}" if binary else kind
    ir = map_ir(kind, f"%r = call {kind} @{intrinsic}({args})",
                decls=f"declare {kind} @{intrinsic}({sig})")
    return ir.replace("ptr %ys) {", "ptr %ys) " + FTZ + " {") if ftz else ir


def bits(ty, x):
    _, u, f, _ = FORMATS[ty]
    data = struct.pack("<"+f, x)
    if ty == "bfloat":
        data = data[2:]
    return struct.unpack("<"+u, data)[0]


def value(ty, x):
    _, u, f, _ = FORMATS[ty]
    data = struct.pack("<"+u, x)
    if ty == "bfloat":
        data = bytes(2)+data
    return struct.unpack("<"+f, data)[0]


def inputs(ty):
    _, u, _, mant = FORMATS[ty]
    sign = bits(ty, -0.0)
    inf = bits(ty, math.inf)
    half = bits(ty, 0.5)
    vals = [0, 1, (1 << mant)-1, 1 << mant, inf, inf+1, inf+(1 << (mant-1)),
            inf-1, half-1, half, half+1, bits(ty, 1.5), bits(ty, 2.5), bits(ty, 1.0)]
    vals += [x | sign for x in vals]
    pairs = [(x, y) for x in vals for y in vals]
    rng = random.Random(429)
    n = struct.calcsize(u)*8
    pairs += [(rng.getrandbits(n), rng.getrandbits(n)) for _ in range(1024-len(pairs))]
    return list(zip(*pairs))


def expected(ty, op, a, b, ftz):
    sign = bits(ty, -0.0)
    if op == "copysign":
        return (a & ~sign) | (b & sign)
    if ftz:
        def flush(v):
            return v & sign if v & (sign-1) < (1 << 23) else v
        a, b = flush(a), flush(b)
    x, y = value(ty, a), value(ty, b)
    if op in MINMAX:
        minimum = op.startswith("min")
        if math.isnan(x) or math.isnan(y):
            if op in ("minimum", "maximum") or (math.isnan(x) and math.isnan(y)):
                return None
            return b if math.isnan(x) else a
        if x == y:
            return a | b if minimum else a & b
        return a if (x < y) == minimum else b
    if math.isnan(x):
        return None
    if not math.isfinite(x):
        return a
    if op == "round":
        whole = math.trunc(abs(x))
        v = whole + (abs(x)-whole >= 0.5)
    else:
        v = {"floor": math.floor, "ceil": math.ceil, "trunc": math.trunc}.get(op, round)(x)
    return bits(ty, math.copysign(v, x))


class FloatOps(unittest.TestCase):
    def test_forms(self):
        for ty, op, mnemonic in (("float", "minimum", "FMNMX.NAN"),
                                 ("half", "maxnum", "HMNMX2 "),
                                 ("bfloat", "minimum", "HMNMX2.BF16_V2.NAN"),
                                 ("double", "maximum", "DSETP."),
                                 ("double", "floor", "FRND.F64.FLOOR"),
                                 ("float", "roundeven", "FRND.F32.ROUND"),
                                 ("bfloat", "ceil", "FRND.BF16.CEIL"),
                                 ("half", "trunc", "FRND.F16.TRUNC")):
            with self.subTest(ty=ty, op=op):
                self.assertIn(mnemonic, compile_ir(source(ty, op)).sass)

    @GPU
    def test_scalar_and_pair(self):
        for ty in FORMATS:
            _, u, _, mant = FORMATS[ty]
            xs, ys = inputs(ty)
            modes = [(False, False)]
            if ty != "double":
                modes.append((True, False))
            if ty == "float":
                modes.append((False, True))
            for pair, ftz in modes:
                ops = MINMAX + ROUNDS + ("copysign", "round")
                for op in ops:
                    with self.subTest(ty=ty, op=op, pair=pair, ftz=ftz):
                        ir = source(ty, op, pair=pair, ftz=ftz)
                        image = compile_ir(ir, schedule_mode="tuned")
                        args = [bytes(1024*struct.calcsize(u)), pack(u, xs), pack(u, ys)]
                        results = launch(image, args, block=512 if pair else 1024)[0]
                        for x, y, got in zip(xs, ys, struct.unpack(f"<1024{u}", results)):
                            want = expected(ty, op, x, y, ftz)
                            if want is None:
                                self.assertTrue(math.isnan(value(ty, got)) and got & (1 << (mant-1)),
                                                (hex(x), hex(y), hex(got)))
                            else:
                                self.assertEqual(got, want, (hex(x), hex(y), hex(got), hex(want)))

    @GPU
    def test_fpclass(self):
        for ty, (suffix, fmt, _, mant) in FORMATS.items():
            xs, ys = inputs(ty)
            sign, infinity = bits(ty, -0.0), bits(ty, math.inf)

            def classify(x):
                magnitude = x & (sign-1)
                negative = bool(x & sign)
                if magnitude > infinity:
                    return 2 if magnitude & (1 << (mant-1)) else 1
                if magnitude == infinity:
                    return 4 if negative else 512
                if magnitude == 0:
                    return 32 if negative else 64
                if magnitude < (1 << mant):
                    return 16 if negative else 128
                return 8 if negative else 256

            for test in [1 << n for n in range(10)] + [3, 0x108, 0x1f8, 0x3ff, 0x169, 0]:
                with self.subTest(ty=ty, mask=test):
                    name = "llvm.is.fpclass." + suffix
                    ir = map_ir(ty, f"""%pred = call i1 @{name}({ty} %x, i32 {test})
                                        %r = zext i1 %pred to i32""", result="i32",
                                decls=f"declare i1 @{name}({ty}, i32 immarg)")
                    if ty == "float":
                        ir = ir.replace("ptr %ys) {", "ptr %ys) " + FTZ + " {")
                    image = compile_ir(ir, schedule_mode="tuned")
                    out = launch(image, [bytes(4096), pack(fmt, xs), pack(fmt, ys)], block=1024)[0]
                    want = [int(bool(classify(x) & test)) for x in xs]
                    for x, found, ref in zip(xs, struct.unpack("<1024I", out), want):
                        self.assertEqual(found, ref, (hex(x), hex(test)))
