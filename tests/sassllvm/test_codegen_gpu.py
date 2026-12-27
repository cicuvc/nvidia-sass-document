"""End-to-end differential tests on an sm_120 device, opt in with SASSLLVM_GPU=1."""
from __future__ import annotations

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
        module.launch(image.allocation.kernel.name, grid=(grid,), block=(block,),
                      shared_mem=shared_mem, args=dev)
        module.synchronize()
        return [bytes(module.device_read(addr, size)) for addr, size in buffers]
    finally:
        for addr, _ in buffers:
            module.devmem_free(addr)


def map_ir(ty, body, result=None, decls=""):
    """Build a one-CTA map over two naturally aligned input arrays."""
    result = result or ty
    size = {"i32": 4, "float": 4, "i64": 8, "double": 8, "<4 x i32>": 16,
            "<2 x i32>": 8}[ty]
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

    def test_inline_tie(self):
        image = compile_ir((EXAMPLES / "inline.ll").read_bytes())
        for a, b in [(13, 7), (0xffffffff, 0), (0x80000001, 0x7ffffffe)]:
            result, = launch(image, [bytes(4), a, b])
            self.assertEqual(result, pack("I", [((a+b)*7+b+a) & 0xffffffff]))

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
            if bits == 32:
                ops.update({"sub": int.__sub__, "and": int.__and__, "xor": int.__xor__, "or": int.__or__})
            for op, fn in ops.items():
                with self.subTest(bits=bits, op=op):
                    self.check_map(map_ir(f"i{bits}", f"%r = {op} i{bits} %x, %y"), fmt, xs, ys,
                                   [fn(x, y) & mask for x, y in zip(xs, ys)])

    def test_shifts(self):
        xs = [0x80000003, 0xff55ff55, 0x7fffffff, 0] * 32
        ys = [i // 4 for i in range(128)]
        for op, fn in [("shl", int.__lshift__), ("lshr", int.__rshift__),
                       ("ashr", lambda a,b: (a - ((a>>31)<<32)) >> b)]:
            with self.subTest(op=op):
                self.check_map(map_ir("i32", f"%r = {op} i32 %x, %y"), "I", xs, ys,
                               [fn(a,b) & 0xffffffff for a,b in zip(xs,ys)])

    def test_fma(self):
        source = map_ir("float", "%r = call float @llvm.fma.f32(float %x, float %y, float -1.0)",
                        decls="declare float @llvm.fma.f32(float, float, float)")
        # All products below and their exact differences from 1 fit in binary64.
        xs = [1 + i * 2.0**-23 for i in range(128)]
        ys = [1 - i * 2.0**-23 for i in range(128)]
        self.check_map(source, "f", xs, ys, [x*y-1 for x,y in zip(xs,ys)])


if __name__ == "__main__":
    unittest.main()
