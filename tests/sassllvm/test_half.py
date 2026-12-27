"""Low-half scalar and packed two-element arithmetic and byte permutations."""
import itertools
import math
import random
import struct
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack


def samples(fmt):
    rng = random.Random(2026)
    base = [0., -0., 1., -1., 1.5, -3., 2.25, 0.125]
    if fmt == "half":
        base += [2**-14, -(2**-20), 2**-24, -(2**-24)]
    def quantize(x):
        return struct.unpack("<e", struct.pack("<e", x))[0] if fmt == "half" else bf16(x)
    def more():
        return [quantize(rng.uniform(-4, 4)) for _ in range(256-len(base))]
    return base + more(), list(reversed(base)) + more(), quantize


def bf16(x):
    raw, = struct.unpack("<I", struct.pack("<f", x))
    bits = (raw + 0x7fff + ((raw >> 16) & 1)) >> 16
    return struct.unpack("<f", struct.pack("<I", bits << 16))[0]


def encode(fmt, values):
    if fmt == "half":
        return pack("e", values)
    return b"".join(struct.pack("<f", bf16(x))[2:] for x in values)


def check_arithmetic(test, fmt):
    xs, ys, quantize = samples(fmt)
    for count in (1, 2):
        ty = f"<2 x {fmt}>" if count == 2 else fmt
        for contract in (False, True):
            flags = " contract" if contract else ""
            ir = map_ir(ty, f"""
                %p = fmul{flags} {ty} %x, %y
                %r = fadd{flags} {ty} %p, %x
            """)
            with test.subTest(ty=ty, contract=contract):
                im = compile_ir(ir, schedule_mode="tuned")
                test.assertIn("HFMA2" if contract else "HMUL2", im.sass)
                if not contract:
                    test.assertIn("HADD2", im.sass)
                    test.assertNotIn("HFMA2", im.sass)
                rounded = [quantize(quantize(x*y)+x) for x, y in zip(xs, ys)]
                fused = [quantize(x*y+x) for x, y in zip(xs, ys)]
                test.assertNotEqual(rounded, fused)
                expected = encode(fmt, fused if contract else rounded)
                args = [bytes(len(expected)), encode(fmt, xs), encode(fmt, ys)]
                test.assertEqual(launch(im, args, block=len(xs)//count)[0], expected)


class Half(unittest.TestCase):
    @GPU
    def test_arithmetic(self):
        check_arithmetic(self, "half")

    @GPU
    def test_half_predicate_and_sign(self):
        xs, ys, _ = samples("half")
        xs[24] = math.nan
        ir = map_ir("half", """
            %cond = fcmp olt half %x, %y
            %neg = fneg half %x
            %abs = call half @llvm.fabs.f16(half %y)
            %r = select i1 %cond, half %neg, half %abs
        """, decls="declare half @llvm.fabs.f16(half)")
        im = compile_ir(ir)
        args = [bytes(512), pack("e", xs), pack("e", ys)]
        self.assertEqual(launch(im, args, block=256)[0],
                         pack("e", [-x if x < y else abs(y) for x, y in zip(xs, ys)]))

    @GPU
    def test_format_pair(self):
        xs, _, _ = samples("half")
        for src, dst, op, a, b in (("half", "float", "fpext", "e", "f"),
                                  ("float", "half", "fptrunc", "f", "e")):
            ty = f"<2 x {src}>"
            target = f"<2 x {dst}>"
            ir = map_ir(ty, f"%r = {op} {ty} %x to {target}", target)
            im = compile_ir(ir)
            if dst == "half":
                self.assertIn("F2FP.F16.F32.PACK_AB", im.sass)
                self.assertNotIn("PRMT", im.sass)
            data = pack(a, xs)
            out = pack(b, xs)
            self.assertEqual(launch(im, [bytes(len(out)), data, data], block=128)[0], out)

    @GPU
    def test_permute(self):
        xs, ys, _ = samples("half")
        ty = "<2 x half>"
        for lo, hi in itertools.product(range(4), repeat=2):
            ir = map_ir(ty, f"%r = shufflevector {ty} %x, {ty} %y, <2 x i32> <i32 {lo},i32 {hi}>")
            im = compile_ir(ir)
            expected = []
            for n in range(0, len(xs), 2):
                pair = xs[n:n+2] + ys[n:n+2]
                expected.extend((pair[lo], pair[hi]))
            args = [bytes(512), pack("e", xs), pack("e", ys)]
            self.assertEqual(launch(im, args, block=128)[0], pack("e", expected))

    @GPU
    def test_insert_extract(self):
        xs, ys, _ = samples("half")
        ty = "<2 x half>"
        for src, dst in itertools.product(range(2), repeat=2):
            ir = map_ir(ty, f"""
                %v = extractelement {ty} %x, i32 {src}
                %r = insertelement {ty} %y, half %v, i32 {dst}
            """)
            im = compile_ir(ir)
            expected = ys[:]
            expected[dst::2] = xs[src::2]
            args = [bytes(512), pack("e", xs), pack("e", ys)]
            self.assertEqual(launch(im, args, block=128)[0], pack("e", expected))
