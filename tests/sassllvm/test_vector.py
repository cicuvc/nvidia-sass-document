"""LLVM vector grouping and scalar lane lowering."""
import random
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import GPU, TID, launch, pack


def vector(ty, body, result=None, extra=""):
    result = result or ty
    return f"""
    {TID}
    {extra}
    define void @vec(ptr %out, ptr %xs, ptr %ys) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %i = zext i32 %t to i64
      %srcx = getelementptr {ty}, ptr %xs, i64 %i
      %srcy = getelementptr {ty}, ptr %ys, i64 %i
      %dst = getelementptr {result}, ptr %out, i64 %i
      %x = load {ty}, ptr %srcx
      %y = load {ty}, ptr %srcy
      {body}
      store {result} %r, ptr %dst
      ret void
    }}
    """


SHUFFLE = vector("<4 x i32>", """
    %a = add <4 x i32> %x, %y
    %b = mul <4 x i32> %a, <i32 2, i32 3, i32 4, i32 5>
    %d = shufflevector <4 x i32> %b, <4 x i32> %a, <4 x i32> <i32 0, i32 2, i32 7, i32 4>
    %f = insertelement <4 x i32> %d, i32 %t, i32 2
    %g = extractelement <4 x i32> %x, i32 0
    %h = insertelement <4 x i32> poison, i32 %g, i64 0
    %k = shufflevector <4 x i32> %h, <4 x i32> poison, <4 x i32> zeroinitializer
    %r = sub <4 x i32> %f, %k
""")


def vector_float(n, contract):
    ty = f"<{n} x float>"
    return vector(ty, f"""
      %neg = fneg {ty} %x
      %prod = fmul {contract} {ty} %neg, %y
      %r = fadd {contract} {ty} %prod, %x
    """)


class Vector(unittest.TestCase):
    def test_extraction(self):
        kernel = select_ir(SHUFFLE)
        packs = [i for i in kernel.instructions if i.origin == "PACK4"]
        self.assertEqual(len(packs), 1)
        self.assertEqual(packs[0].word_copies, tuple((0, k, k, 0) for k in range(4)))
        self.assertTrue(packs[0].early)
        for index in ("%t", "4", "-1"):
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "vector index"):
                select_ir(SHUFFLE.replace("%x, i32 0", f"%x, i32 {index}"))

    def test_fp_contract(self):
        for width in (2, 4):
            for contract in ("", "contract"):
                source = vector_float(width, contract)
                image = compile_ir(source)
                self.assertEqual(image.sass.count("FFMA "), width if contract else 0)
                self.assertEqual(image.sass.count("FMUL "), 0 if contract else width)

    @GPU
    def test_shuffle(self):
        rng = random.Random(3325)
        xs, ys = [[rng.getrandbits(32) for _ in range(512)] for _ in range(2)]
        reference = []
        for t in range(128):
            i = 4*t
            a = [x+y for x, y in zip(xs[i:i+4], ys[i:i+4])]
            reference.extend((x-xs[i]) & 0xffffffff for x in (a[0]*2, a[2]*4, t, a[0]))
        for mode in ("default", "tuned"):
            for order in (False, True):
                image = compile_ir(SHUFFLE, schedule_mode=mode, reorder=order)
                result = launch(image, [bytes(2048), pack("I", xs), pack("I", ys)], block=128)[0]
                self.assertEqual(result, pack("I", reference))

    @GPU
    def test_elementwise(self):
        rng = random.Random(888)
        for width in (2, 4):
            xs = [rng.randint(-64, 64) * 0.125 for _ in range(128*width)]
            ys = [rng.randint(-64, 64) * 0.125 for _ in range(128*width)]
            for contract in ("", "contract"):
                image = compile_ir(vector_float(width, contract))
                ref = pack("f", [(-x)*y+x for x, y in zip(xs, ys)])
                result = launch(image, [bytes(len(ref)), pack("f", xs), pack("f", ys)], block=128)
                self.assertEqual(result[0], ref)

    @GPU
    def test_vector_select(self):
        ir = vector("<2 x i32>", """
            %p = icmp ult i32 %t, 71
            %v = select i1 %p, <2 x i32> %x, <2 x i32> %y
            %r = bitcast <2 x i32> %v to i64
        """, "i64")
        image = compile_ir(ir)
        args = [bytes(1024), bytes([0xff])*1024, bytes([0x33])*1024]
        self.assertEqual(launch(image, args, block=128)[0], args[1][:568] + args[2][568:])
