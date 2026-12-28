"""NVVM instruction-local rounding against an integer oracle for finite inputs."""
from itertools import product
import random
import struct
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack
from test_floatops import FTZ


def forms():
    for op, direction in product(("add", "mul", "fma"), ("rn", "rm", "rp", "rz")):
        yield op, direction, 64, False, False
        for ftz in (False, True):
            yield op, direction, 32, ftz, False
            if op != "mul":
                yield op, direction, 32, ftz, True


def source(op, direction, bits, ftz, sat):
    ty = "float" if bits == 32 else "double"
    name = f"llvm.nvvm.{op}.{direction}" + ".ftz" * ftz + ".sat" * sat + "." + ty[0]
    args = ("x", "y", "z") if op == "fma" else ("x", "y")
    sig = ", ".join([ty] * len(args))
    values = ", ".join(f"{ty} %{x}" for x in args)
    body = f"%z = load {ty}, ptr %dst\n" if op == "fma" else ""
    body += f"%r = call {ty} @{name}({values})"
    ir = map_ir(ty, body, decls=f"declare {ty} @{name}({sig})")
    # Explicit FP32 behavior must also hold in a function with the opposite mode.
    if not ftz and bits == 32:
        ir = ir.replace("ptr %ys) {", "ptr %ys) " + FTZ + " {")
    return ir


def two_steps(ty):
    """Separate rounding nodes even with contract, a sign and a literal."""
    mul, add = f"llvm.nvvm.mul.rn.{ty[0]}", f"llvm.nvvm.add.rp.{ty[0]}"
    decls = "\n".join(f"declare {ty} @{op}({ty}, {ty})" for op in (mul, add))
    return map_ir(ty, f"""
      %a = fneg {ty} %x
      %m = call contract {ty} @{mul}({ty} %a, {ty} %y)
      %r = call contract {ty} @{add}({ty} %m, {ty} 1.0)""", decls=decls)


def parameters(bits):
    return (23, 127) if bits == 32 else (52, 1023)


def oracle(op, direction, bits, ftz, sat, x, y, z):
    # Represent every finite operand as an integer times 2^-scale, then
    # round the exact answer on the grid for its actual leading exponent.
    p, bias = parameters(bits)
    scale = bias + p - 1
    sign = 1 << (bits - 1)
    inf = (2*bias + 1) << p
    one = bias << p

    def value(a):
        e, f = divmod(a & (sign-1), 1 << p)
        n = ((1 << p) + f) << (e-1) if e else (0 if ftz else f)
        return -n if a & sign else n

    a, b, c = map(value, (x, y, z))
    if op == "mul":
        total = a * b
        zero_sign = (x ^ y) & sign
    else:
        if op == "add":
            c, z, b, y = b, y, 1 << scale, one
        total = a * b + (c << scale)
        # A product zero and addend zero with equal signs keep that sign.
        zero_sign = (z & sign if (x ^ y ^ z) & sign == 0 else
                     sign if direction == "rm" else 0)
    if not total:
        return 0 if sat else zero_sign
    neg, n = total < 0, abs(total)
    # The sm_120 FTZ instruction checks tininess before rounding. In
    # particular 0x00800000 * 0x3f7fffff flushes even under RN and RP.
    if ftz and n < 1 << (scale + p):
        return sign if neg and not sat else 0
    shift = max(scale, n.bit_length() - 1 - p)
    q, rem = divmod(n, 1 << shift)
    away = direction == ("rm" if neg else "rp")
    if direction == "rn":
        half = 1 << (shift-1)
        q += rem > half or (rem == half and q & 1)
    elif rem and away:
        q += 1
    mag = ((shift - scale) << p) + q
    if mag >= inf:
        mag = inf if (away or direction == "rn") else inf - 1
    if sat:
        return 0 if neg else min(one, mag)
    return mag | (sign if neg else 0)


def cases(bits):
    p, bias = parameters(bits)
    sign = 1 << (bits-1)
    one = bias << p
    half_ulp = (bias-p-1) << p
    big = ((2*bias+1) << p) - 1
    rng = random.Random(451 + bits)
    items = [0, sign, 1, sign + 1, (1 << p)-1, 1 << p, one, one-1, one+1,
             one | sign, big, big | sign, half_ulp, half_ulp | sign]
    data = [(x, y, rng.choice(items)) for x, y in product(items, repeat=2)]
    data.extend([(one+1, one-2, sign | one), (one, one, sign | one),
                 (sign | one, one, one), (one, one, half_ulp)])
    for s in (0, sign):
        data.extend([((1 << p) | s, one - step, 0) for step in range(4)])
    while len(data) < 512:
        data.append(tuple(rng.randint(0, big) | rng.choice((0, sign)) for _ in range(3)))
    return data


class ExplicitArithmetic(unittest.TestCase):
    def test_select(self):
        for form in forms():
            op, direction, bits, ftz, sat = form
            name = ("F" if bits == 32 else "D") + op.upper()
            name += ".FTZ" * ftz + "." + direction.upper() + ".SAT" * sat
            with self.subTest(form=form):
                self.assertIn(name + " ", compile_ir(source(*form)).sass)

    def test_fold_operands_without_contraction(self):
        for ty, prefix, literal in (("float", "F", "3F800000"), ("double", "D", "3FF00000")):
            for prepare in (False, True):
                with self.subTest(ty=ty, prepare=prepare):
                    asm = compile_ir(two_steps(ty), prepare=prepare).sass
                    self.assertRegex(asm, rf"{prefix}MUL\.RN .*?, -")
                    self.assertRegex(asm, rf"{prefix}ADD\.RP .*?, 0f{literal};")
                    self.assertNotIn(prefix + "FMA", asm)

    @GPU
    def test_separate_rounds(self):
        for ty, fmt, p in (("float", "f", 23), ("double", "d", 52)):
            eps = 2.0**-p
            # A fused operation would give eps**2 for the first lane. The
            # second lane distinguishes rounding toward +inf from nearest.
            x = pack(fmt, [1 + eps, -eps/2])
            y = pack(fmt, [1 - eps, 1.0])
            for prepare in (False, True):
                with self.subTest(ty=ty, prepare=prepare):
                    image = compile_ir(two_steps(ty), prepare=prepare, schedule_mode="tuned")
                    out, _, _ = launch(image, [bytes(len(x)), x, y], block=2)
                    self.assertEqual(pack(fmt, [0.0, 1 + eps]), out)

    @GPU
    def test_directed_rounding(self):
        for form in forms():
            bits = form[2]
            data = cases(bits)
            fmt = "I" if bits == 32 else "Q"
            expected = [oracle(*form, *args) for args in data]
            x, y, z = [pack(fmt, words) for words in zip(*data)]
            for mode in ("default", "tuned"):
                with self.subTest(form=form, mode=mode):
                    image = compile_ir(source(*form), schedule_mode=mode)
                    out, _, _ = launch(image, [z, x, y], block=len(data))
                    for args, ref, actual in zip(data, expected, struct.unpack(f"<{len(data)}{fmt}", out)):
                        self.assertEqual(ref, actual, (tuple(map(hex, args)), hex(ref), hex(actual)))
