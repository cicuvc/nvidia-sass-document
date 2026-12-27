"""bfloat storage is a raw halfword, including across LLVM SSA and asm."""
import math
import struct
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack
from test_conversions import FTZ, INTS, cast, integer_bits, readback
from test_half import bf16, check_arithmetic, encode, samples


MIXED = """
define void @mixed(ptr %out, bfloat "sass.bind"="R10" %a, half %x) {
  %t = fmul bfloat %a, 0xR4000
  %v = call bfloat @llvm.fma.bf16(bfloat %a, bfloat %t, bfloat 0xR3F80), !sass.bind !0
  %d = call bfloat asm "MOV $0, $1;", "=h,h"(bfloat %v)
  %a0 = fpext bfloat %d to float
  %b0 = fpext half %x to float
  %c = fcmp olt bfloat %a, 0xR3F80
  %y = select i1 %c, float %a0, float %b0
  store float %y, ptr %out
  ret void
}
declare bfloat @llvm.fma.bf16(bfloat, bfloat, bfloat)
!0 = !{!"R16"}
"""


class BFloat(unittest.TestCase):
    def test_format_safety(self):
        im = compile_ir(MIXED)
        for op in ("F2F.F32.F16 ", "F2F.F32.BF16 ", "HFMA2.BF16_V2 R16",
                   "HSETP2.BF16_V2.LT", "LDC.U16 R10"):
            self.assertIn(op, im.sass)
        with self.assertRaisesRegex(ValueError, "unsupported bfloat operation"):
            compile_ir(map_ir("bfloat", "%r = fdiv bfloat %x, %y"))
        with self.assertRaisesRegex(ValueError, "scalar integer"):
            compile_ir(cast("bfloat", "fptosi", "i24"))

    @GPU
    def test_mixed_arguments(self):
        im = compile_ir(MIXED)
        for bits, expected in [(0x4000, 4.), (0x3f00, 1.5), (0xbf80, 3.), (0x7fc0, 4.)]:
            self.assertEqual(launch(im, [bytes(4), bits, 0x4400])[0], pack("f", [expected]))

    @GPU
    def test_arithmetic(self):
        check_arithmetic(self, "bfloat")

    @GPU
    def test_int_conversions(self):
        for bits, code in INTS.items():
            for signed in (False, True):
                fmt = code if signed else code.upper()
                ty = f"i{bits}"
                lo = -(1 << (bits-1)) if signed else 0
                hi = (1 << (bits-signed)) - 1
                xs = [lo, hi, -1 if signed else 1, 0, 47]
                if bits >= 16:
                    halfway = (1 << (bits-2)) + (1 << (bits-10))
                    xs.extend([halfway-1, halfway, halfway+1])
                with self.subTest(bits=bits, signed=signed):
                    im = compile_ir(cast(ty, "sitofp" if signed else "uitofp", "bfloat"))
                    ref = pack("H", [integer_bits(x, "bf") for x in xs])
                    self.assertEqual(readback(im, pack(fmt, xs), len(xs), 2), ref)
                    im = compile_ir(cast("bfloat", "fptosi" if signed else "fptoui", ty))
                    v = [lo, -1.75 if signed else 0.875, 2.5, hi//2, 12.75]
                    ref = pack(fmt, [int(bf16(x)) for x in v])
                    self.assertEqual(readback(im, encode("bfloat", v), len(v), bits//8), ref)

    @GPU
    def test_real_conversions(self):
        for lanes, real, code in ((1, "float", "f"), (2, "float", "f"), (1, "double", "d")):
            bf = "bfloat" if lanes == 1 else "<2 x bfloat>"
            ty = real if lanes == 1 else "<2 x float>"
            for attr in ("", FTZ):
                with self.subTest(ty=ty, ftz=attr):
                    xs = [0., -0., 1., 1.+2**-8, 1.+3*2**-8, -2.5, 2**-128, -(2**-133)]
                    n = len(xs)//lanes
                    tiny = attr and real == "float"
                    vals = [math.copysign(0., x) if tiny and abs(x) < 2**-126 else x for x in xs]
                    im = compile_ir(cast(ty, "fptrunc", bf, attr))
                    self.assertEqual(readback(im, pack(code, xs), n, lanes*2),
                                     encode("bfloat", vals))
                    im = compile_ir(cast(bf, "fpext", ty, attr))
                    out = readback(im, encode("bfloat", xs), n, lanes*struct.calcsize(code))
                    self.assertEqual(out, pack(code, [bf16(x) for x in vals]))

    @GPU
    def test_constants_and_select(self):
        xs, ys, _ = samples("bfloat")
        ty = "<2 x bfloat>"
        ir = map_ir(ty, f"""
          %z = fsub {ty} %x, <bfloat 0xR4000, bfloat 0xR3F80>
          %c = icmp ult i32 %t, 64
          %r = select i1 %c, {ty} %z, {ty} %y
        """)
        im = compile_ir(ir)
        expected = [x-(1 if i%2 else 2) for i, x in enumerate(xs[:128])] + ys[128:]
        actual = launch(im, [bytes(512), encode("bfloat", xs), encode("bfloat", ys)], block=128)
        self.assertEqual(actual[0], encode("bfloat", expected))

    @GPU
    def test_single_round_and_nvvm_pack(self):
        # Both neighbors of the tie round to the same float. Rounding
        # double directly to bfloat must still distinguish them.
        xs = [1 + 2**-8 + delta for delta in (-2**-35, 0, 2**-35)]
        im = compile_ir(cast("double", "fptrunc", "bfloat"))
        self.assertEqual(readback(im, pack("d", xs), 3, 2), pack("H", [0x3f80, 0x3f80, 0x3f81]))
        ir = map_ir("float", "%r = call <2 x bfloat> @llvm.nvvm.ff2bf16x2.rn(float %x, float %y)",
                    "<2 x bfloat>", "declare <2 x bfloat> @llvm.nvvm.ff2bf16x2.rn(float, float)")
        im = compile_ir(ir)
        args = [bytes(4), pack("f", [1]), pack("f", [2])]
        self.assertEqual(launch(im, args)[0], pack("H", [0x4000, 0x3f80]))
