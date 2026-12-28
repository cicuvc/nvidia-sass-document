"""MIR constant layouts, indexed loads and their ELF images on sm_120."""
import struct
import unittest

from assembler import assemble
from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack
from tools.cubin_reader import ELFReader


TABLE = (EXAMPLES / "table.ll").read_text()
NARROW = 'target datalayout = "e-p:64:64-p4:32:32-i64:64"\n' + TABLE
CAST = TABLE.replace("ptr addrspace(4) @table", "ptr addrspacecast (ptr addrspace(4) @table to ptr)").replace(
    "ptr addrspace(4) %src", "ptr %src")
VALUES = [0, 1, -2, 3, 127, -128, 32767, -32768]

STRUCT = """
%rec = type { i8, [2 x double], <4 x i32>, [3 x i16] }
@data = internal addrspace(4) constant %rec {
    i8 -12, [2 x double] [double -0.0, double 3.25],
    <4 x i32> <i32 11, i32 22, i32 33, i32 44>, [3 x i16] zeroinitializer }, align 16
@unused = internal addrspace(4) constant [99999 x i8] zeroinitializer
define void @lookup(ptr %out) {
  %src = getelementptr %rec, ptr addrspace(4) @data, i64 0, i32 2
  %v = load <4 x i32>, ptr addrspace(4) %src, align 16
  store <4 x i32> %v, ptr %out, align 16
  ret void
}
"""

LAST = """
@data = internal addrspace(4) constant { [65528 x i8], i64 }
  { [65528 x i8] zeroinitializer, i64 81985529216486895 }, align 8
define void @last(ptr %out) {
  %ptr = getelementptr i8, ptr addrspace(4) @data, i64 65528
  %v = load i64, ptr addrspace(4) %ptr, align 8
  store i64 %v, ptr %out, align 8
  ret void
}
"""

BYTE = """
@a = internal addrspace(4) constant [4 x i8] [i8 0, i8 127, i8 -1, i8 -2]
@b = internal addrspace(4) constant [4 x i8] [i8 1, i8 -128, i8 9, i8 7]
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
define void @mixed(ptr %out) {
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %first = icmp ult i32 %t, 4
  %base = select i1 %first, ptr addrspace(4) @a, ptr addrspace(4) @b
  %i = and i32 %t, 3
  %p = getelementptr i8, ptr addrspace(4) %base, i32 %i
  %v = load i8, ptr addrspace(4) %p, align 1
  %w = zext i8 %v to i32
  %dst = getelementptr i32, ptr %out, i32 %t
  store i32 %w, ptr %dst, align 4
  ret void
}
"""

MOVE = """
@lut = internal addrspace(4) constant [8 x i32]
  [i32 -9, i32 2, i32 3, i32 777, i32 5, i32 6, i32 7, i32 8], align 16
declare void @llvm.memmove.p0.p4.i64(ptr, ptr addrspace(4), i64, i1 immarg)
define void @move(ptr %out, i64 %n) {
  call void @llvm.memmove.p0.p4.i64(ptr align 16 %out, ptr addrspace(4) align 16 @lut, i64 %n, i1 0)
  ret void
}
"""


class ConstantMemory(unittest.TestCase):
    def test_indexed(self):
        for ir in (TABLE, NARROW, CAST):
            image = compile_ir(ir)
            self.assertEqual(image.sass.count("c[0x3]"), 2)
            self.assertIn("+0x10]", image.sass)
            self.assertIn("LDC.S16", image.sass)
            self.assertNotIn("LDG.", image.sass)
            data = struct.pack("<I12x8h", 17, *VALUES)
            self.assertEqual(image.allocation.kernel.constant3, data.hex())
            self.assertEqual(ELFReader(image.cubin).section(".nv.constant3"), data)
            self.assertEqual(assemble(image.sass), image.cubin)

    def test_layout(self):
        image = compile_ir(STRUCT)
        data = struct.pack("<b7xdd8x4I16x", -12, -0., 3.25, 11, 22, 33, 44)
        self.assertEqual(ELFReader(image.cubin).section(".nv.constant3"), data)
        self.assertIn("c[0x3][0x20]", image.sass)
        self.assertIn("c[0x3][0x28]", image.sass)
        self.assertIn("LDC.U8", compile_ir(BYTE).sass)
        self.assertIn("LDC.S8", compile_ir(BYTE.replace("zext", "sext")).sass)

    def test_last_word(self):
        image = compile_ir(LAST)
        data = bytes(65528) + bytes.fromhex("efcdab8967452301")
        self.assertEqual(ELFReader(image.cubin).section(".nv.constant3"), data)
        self.assertIn("c[0x3][0xfff8]", image.sass)

    def test_reject(self):
        for old, new, reason in [
            ("constant i32 17", "global i32 17", "initialized addrspace"),
            ("internal addrspace(4) constant i32 17", "external addrspace(4) constant i32",
             "initialized addrspace"),
            ("%factor =", "store i32 8, ptr addrspace(4) @scale\n  %factor =", "non-atomic"),
            ("%factor =", "%escape = ptrtoint ptr addrspace(4) @scale to i64\n  %factor =", "non-atomic"),
            ("load i32, ptr addrspace(4) @scale, align",
             "load atomic i32, ptr addrspace(4) @scale monotonic, align", "non-atomic"),
            ("constant i32 17", "constant [65537 x i8] zeroinitializer", "64 KiB"),
        ]:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                select_ir(TABLE.replace(old, new))

    def test_simulator(self):
        from sassllvm.editor import Session
        from sassllvm.editor_validation import ValidationError, find_semu

        try:
            find_semu()
        except ValidationError as error:
            self.skipTest(str(error))
        session = Session(select_ir(TABLE), allow_execution="semu")
        case = {"block": [32], "args": [{"buffer": "out"}], "buffers": {"out": {"size": 128}},
                "expected": {"out": pack("i", [v * 17 for v in VALUES] * 4).hex()}}
        result = session.dispatch({"op": "validate", "base": session.revision,
                                   "cases": [case], "edits": [{"op": "order"}]})
        self.assertTrue(result["ok"], result)

    @GPU
    def test_dynamic_transfer(self):
        want = pack("i", [-9, 2, 3, 777, 5, 6, 7, 8])
        init = b"\x81" * 32
        for op in ("memcpy", "memmove"):
            image = compile_ir(MOVE.replace("memmove", op))
            self.assertIn("c[0x3]", image.sass)
            for n in (0, 1, 7, 15, 16, 17, 31, 32):
                with self.subTest(op=op, n=n):
                    self.assertEqual(launch(image, [init, n]), [want[:n] + init[n:]])

    @GPU
    def test_lookup(self):
        bytevals = [0, 127, -1, -2, 1, -128, 9, 7]
        for mode in ("default", "tuned"):
            for ir, expected in [
                *[(s, pack("i", [v*17 for v in VALUES]*4)) for s in (TABLE, NARROW, CAST)],
                (BYTE, pack("I", [v & 255 for v in bytevals])),
                (BYTE.replace("zext", "sext"), pack("i", bytevals)),
                (LAST, bytes.fromhex("efcdab8967452301")),
                (STRUCT, pack("I", [11, 22, 33, 44])),
            ]:
                block = 1 if ir in (LAST, STRUCT) else len(expected) // 4
                with self.subTest(mode=mode, ir=ir[:45]):
                    image = compile_ir(ir, schedule_mode=mode)
                    buf, = launch(image, [bytes(len(expected))], block=block)
                    self.assertEqual(buf, expected)
