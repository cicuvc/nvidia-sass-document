"""End-to-end differential tests on an sm_120 device, opt in with SASSLLVM_GPU=1."""
from __future__ import annotations

import math
import operator
import os
from pathlib import Path
import random
import struct
import unittest

from assembler import CudaModule
from sassllvm import compile_ir

EXAMPLES = Path(__file__).resolve().parents[2] / "llvm-sass/examples"
TID = "declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()"
GPU = unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")


def pack(fmt, values):
    return struct.pack(f"<{len(values)}{fmt}", *values)


def launch(image, args, *, block=1, grid=1, shared_mem=0):
    """Each bytes argument initializes a distinct device buffer; return their contents."""
    module = CudaModule(image.cubin)
    dev, buffers = [], []
    try:
        for arg in args:
            if isinstance(arg, bytes):
                addr = module.devmem_alloc(len(arg))
                buffers.append((addr, len(arg)))
                module.device_write(addr, arg)
                dev.append(addr)
            else:
                dev.append(arg)
        module.launch(image.allocation.kernel.name, grid=grid if isinstance(grid, tuple) else (grid,),
                      block=(block,),
                      shared_mem=shared_mem, args=dev)
        module.synchronize()
        return [bytes(module.device_read(addr, size)) for addr, size in buffers]
    finally:
        for addr, _ in buffers:
            module.devmem_free(addr)


def map_ir(ty, body, result=None, decls=""):
    """Build a one-CTA map over two naturally aligned input arrays."""
    result = result or ty
    size = {"i8": 1, "i16": 2, "half": 2, "bfloat": 2,
            "i32": 4, "float": 4, "i64": 8, "double": 8, "<4 x i32>": 16,
            "<2 x i32>": 8, "<2 x half>": 4, "<2 x bfloat>": 4, "<2 x float>": 8}[ty]
    return f"""
    {TID}
    {decls}
    define void @test(ptr %out, ptr %xs, ptr %ys) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %i = zext i32 %t to i64
      %xp = getelementptr {ty}, ptr %xs, i64 %i
      %yp = getelementptr {ty}, ptr %ys, i64 %i
      %dst = getelementptr {result}, ptr %out, i64 %i
      %x = load {ty}, ptr %xp, align {size}
      %y = load {ty}, ptr %yp, align {size}
      {body}
      store {result} %r, ptr %dst
      ret void
    }}
    """


@GPU
class CodegenGPU(unittest.TestCase):
    def test_guarded_grid(self):
        for reorder in [True, False]:
            for reuse in [True, False]:
                image = compile_ir((EXAMPLES / "vadd.ll").read_bytes(), reorder=reorder, reuse=reuse)
                count = 4224
                a = pack("f", [1.5 * i for i in range(count)])
                b = pack("f", [i - 6 for i in range(count)])
                for n in [0, 1, 32, 4099, count]:
                    out = b"\xab" * (4 * count)
                    actual = launch(image, [out, a, b, n], block=128, grid=33)
                    self.assertEqual(actual[0], pack("f", [2.5*i-6 for i in range(n)]) + out[4*n:])
                    self.assertEqual(actual[1:], [a, b])

    def test_source_bindings(self):
        for mode in ("default", "tuned"):
            image = compile_ir((EXAMPLES / "bind.ll").read_bytes(), schedule_mode=mode)
            for x in (0, 1, 15, 16, 0xffffffff):
                self.assertEqual(launch(image, [bytes(4), x])[0],
                                 pack("I", [2*x if x < 16 else x]))

    def test_inline_tie(self):
        image = compile_ir((EXAMPLES / "inline.ll").read_bytes())
        for a, b in [(13, 7), (0xffffffff, 0), (0x80000001, 0x7ffffffe)]:
            result, = launch(image, [bytes(4), a, b])
            self.assertEqual(result, pack("I", [((a+b)*7+b+a) & 0xffffffff]))

    def test_fixed_inline(self):
        source = (EXAMPLES / "fixed.ll").read_bytes()
        for name, expected in [
            ("fixed", lambda x: 2*x + 16),
            ("tied", lambda x: 2*x + 16),
            ("scratch", lambda x: 2*x),
            ("pred", lambda x: 5 if x < 16 else 17),
            ("twice", lambda x: 2*x + 3),
        ]:
            for mode in ("default", "tuned"):
                image = compile_ir(source, kernel=name, schedule_mode=mode)
                for x in (0, 15, 16, 0xffffffff):
                    with self.subTest(name=name, x=x, mode=mode):
                        self.assertEqual(launch(image, [bytes(4), x])[0],
                                         pack("I", [expected(x) & 0xffffffff]))
        image = compile_ir(source, kernel="group")
        x = 0x12345678abcdef01
        self.assertEqual(launch(image, [bytes(8), x])[0], pack("Q", [x]))

    def test_loop_phi(self):
        expected = [0, 1]
        for _ in range(126):
            expected.append((expected[-1] + expected[-2]) & 0xffffffff)
        for reorder in [True, False]:
            for reuse in [True, False]:
                image = compile_ir((EXAMPLES / "loop.ll").read_bytes(), reorder=reorder, reuse=reuse)
                self.assertEqual(launch(image, [bytes(512)], block=128)[0], pack("I", expected))

    def check_map(self, source, fmt, xs, ys, expected, outfmt=None, **options):
        image = compile_ir(source, **options)
        result = pack(outfmt or fmt, expected)
        got = launch(image, [bytes(len(result)), pack(fmt, xs), pack(fmt, ys)], block=len(xs))[0]
        if got != result:
            stride = struct.calcsize(outfmt or fmt)
            i = next(i for i, pair in enumerate(zip(got, result)) if pair[0] != pair[1]) // stride
            self.fail(f"lane {i}, x={xs[i]}, y={ys[i]}, expected {expected[i]}, "
                      f"got {struct.unpack_from('<' + (outfmt or fmt), got, i*stride)[0]}\n{image.sass}")

    def test_integer(self):
        rng = random.Random(312)
        for bits, fmt in [(32, "I"), (64, "Q")]:
            mask = (1 << bits) - 1
            xs = [0, 1, mask, mask//2, mask//2+1, *[rng.getrandbits(bits) for _ in range(251)]]
            ys = xs[::-1]
            ops = {"add": int.__add__, "mul": int.__mul__}
            ops.update({"sub": int.__sub__, "and": int.__and__, "xor": int.__xor__, "or": int.__or__})
            for op, fn in ops.items():
                with self.subTest(bits=bits, op=op):
                    self.check_map(map_ir(f"i{bits}", f"%r = {op} i{bits} %x, %y"), fmt, xs, ys,
                                   [fn(x, y) & mask for x, y in zip(xs, ys)])

    def test_immediate_bits(self):
        for op, fn in [("add",operator.add), ("sub",operator.sub), ("mul",operator.mul),
                       ("and",operator.and_), ("xor",operator.xor), ("or",operator.or_)]:
            for val in [0, 1, 0x80000000, 0xffffffff]:
                xs = [0, 1, 2, 3, 0xffffffff, 0x80000000]
                self.check_map(map_ir("i32", f"%r = {op} i32 %x, {val}"), "I", xs, xs,
                               [fn(x, val) & 0xffffffff for x in xs])
        for op, fn in [("fadd",operator.add), ("fsub",operator.sub), ("fmul",operator.mul)]:
            for val in ["0.0", "-0.0", "1.0", "-2.75", "25.0"]:
                xs = [0.0, -0.0, 1.0, 2.0, -55.0, 66.0]
                self.check_map(map_ir("float", f"%r = {op} float %x, {val}"), "f", xs, xs,
                               [fn(x, float(val)) for x in xs])

    def test_offset(self):
        ir = """define void @offset(ptr %out, ptr %xs, i32 %factor) {
          %p = getelementptr i32, ptr %xs, i64 3
          %x = load i32, ptr %p
          %a = add i32 %x, 21
          %b = mul i32 %a, %factor
          %r = xor i32 %b, 255
          %o = getelementptr i32, ptr %out, i64 1
          store i32 %r, ptr %o
          ret void
        }"""
        for mode in ("default", "tuned"):
            image = compile_ir(ir, schedule_mode=mode)
            self.assertIn("+0xc]", image.sass)
            self.assertIn("+0x4]", image.sass)
            self.assertNotIn("MOV32I", image.sass)
            got = launch(image, [bytes(12), pack("I", [5, 6, 7, 8]), 1234])[0]
            self.assertEqual(got, pack("I", [0, ((8+21)*1234)^255, 0]))

    def test_shifts(self):
        xs = [0x80000003, 0xff55ff55, 0x7fffffff, 0] * 32
        ys = [i // 4 for i in range(128)]
        for op, fn in [("shl", int.__lshift__), ("lshr", int.__rshift__),
                       ("ashr", lambda a,b: (a - ((a>>31)<<32)) >> b)]:
            with self.subTest(op=op):
                self.check_map(map_ir("i32", f"%r = {op} i32 %x, %y"), "I", xs, ys,
                               [fn(a,b) & 0xffffffff for a,b in zip(xs,ys)])

    def test_wide_shifts(self):
        xs = [0x8000000312345678, 0xff55ff5587124323, 0x7fffffffffffffff, 0] * 64
        ys = [i // 4 for i in range(256)]
        for op, fn in [("shl", int.__lshift__), ("lshr", int.__rshift__),
                       ("ashr", lambda a,b: (a - ((a>>63)<<64)) >> b)]:
            with self.subTest(op=op):
                self.check_map(map_ir("i64", f"%r = {op} i64 %x, %y"), "Q", xs, ys,
                               [fn(a,b) & 0xffffffffffffffff for a,b in zip(xs,ys)])

    def test_integer_compare(self):
        for bits, fmt in [(32,"I"),(64,"Q")]:
            sign = 1 << (bits - 1)
            values = [0, 1, 2, sign-1, sign, sign+1, 2*sign-1]
            if bits == 64:
                values.extend([0xffffffff, 0x100000000, 0x100000001, sign+0xffffffff])
            pairs = [(x,y) for x in values for y in values]
            xs, ys = zip(*pairs)
            for cond in ("eq","ne","ult","ule","ugt","uge","slt","sle","sgt","sge"):
                def compare(x,y):
                    if cond.startswith("s"):
                        x, y = x ^ sign, y ^ sign
                    return getattr(operator,cond[-2:])(x,y)
                with self.subTest(bits=bits, cond=cond):
                    source = map_ir(f"i{bits}", f"""
                       %p = icmp {cond} i{bits} %x, %y
                       %r = zext i1 %p to i32""", result="i32")
                    self.check_map(source, fmt, xs, ys, [compare(x,y) for x,y in pairs], "I")

    def test_predicate_logic(self):
        for bits,fmt in [(32,"I"),(64,"Q")]:
            xs = [0,1,2,3,4,5,6,7] * 4
            ys = [i // 8 for i in range(32)]
            for op in ["and","or","xor","select"]:
                with self.subTest(op=op, bits=bits):
                    logic = f"{op} i1 %a, %b" if op != "select" else "select i1 %a, i1 %b, i1 true"
                    source = map_ir(f"i{bits}",f"""
                      %a = trunc i{bits} %x to i1
                      %b = trunc i{bits} %y to i1
                      %p = {logic}
                      %r = sext i1 %p to i{bits}""")
                    fn = {"and": operator.and_, "or": operator.or_, "xor": operator.xor,
                          "select": lambda a,b: b if a else True}[op]
                    self.check_map(source, fmt, xs, ys, [
                        ((1<<bits)-1) * fn(x&1,y&1) for x,y in zip(xs,ys)])

    def test_fma(self):
        source = map_ir("float", "%r = call float @llvm.fma.f32(float %x, float %y, float -1.0)",
                        decls="declare float @llvm.fma.f32(float, float, float)")
        # All products below and their exact differences from 1 fit in binary64.
        xs = [1 + i * 2.0**-23 for i in range(128)]
        ys = [1 - i * 2.0**-23 for i in range(128)]
        self.check_map(source, "f", xs, ys, [x*y-1 for x,y in zip(xs,ys)])

    def test_contract(self):
        xs = [1 + i * 2.0**-23 for i in range(128)]
        ys = [1 - i * 2.0**-23 for i in range(128)]
        for mul in ("", "contract"):
            for add in ("", "contract"):
                source = map_ir("float", f"""
                %m = fmul {mul} float %x, %y
                %r = fadd {add} float %m, -1.0""")
                fused = bool(mul and add)
                expected = [x*y-1 for x,y in zip(xs,ys)] if fused else [0.0]*128
                with self.subTest(mul=mul, add=add):
                    self.assertEqual("FFMA" in compile_ir(source).sass, fused)
                    self.check_map(source, "f", xs, ys, expected)

    def test_double_and_sign(self):
        xs = [float(v-61)/3 for v in range(128)]
        ys = [float(3*v+1)/7 for v in range(128)]
        for op, fn in [("fadd", operator.add), ("fsub", operator.sub), ("fmul", operator.mul)]:
            with self.subTest(op=op):
                self.check_map(map_ir("double", f"%r = {op} double %x, %y"), "d", xs, ys,
                               [fn(x, y) for x, y in zip(xs, ys)])
        for ty, fmt in [("float", "f"), ("double", "d")]:
            with self.subTest(ty=ty):
                self.check_map(map_ir(ty, f"%r = fneg {ty} %x"), fmt, xs, ys,
                               [-x for x in xs])
                source = map_ir(ty, f"%r = call {ty} @llvm.fabs.f{struct.calcsize(fmt)*8}({ty} %x)",
                                decls=f"declare {ty} @llvm.fabs.f{struct.calcsize(fmt)*8}({ty})")
                self.check_map(source, fmt, xs, ys, [abs(x) for x in xs])

    def test_float_compare(self):
        values = [-math.inf, -1.0, -0.0, 0.0, 1.0, math.inf, math.nan]
        pairs = [(x,y) for x in values for y in values]
        xs, ys = zip(*pairs)
        for ty, fmt in [("float", "f"), ("double", "d")]:
            for cond in ("oeq","one","olt","ole","ogt","oge","ord","uno",
                         "ueq","une","ult","ule","ugt","uge"):
                def compare(x,y):
                    if math.isnan(x) or math.isnan(y):
                        return cond.startswith("u")
                    if cond in ("ord","uno"):
                        return cond == "ord"
                    return getattr(operator,cond[1:])(x,y)
                with self.subTest(ty=ty, cond=cond):
                    source = map_ir(ty, f"""
                       %p = fcmp {cond} {ty} %x, %y
                       %r = select i1 %p, i32 1, i32 0""", result="i32")
                    self.check_map(source, fmt, xs, ys, [compare(x,y) for x,y in pairs], "I")


if __name__ == "__main__":
    unittest.main()
