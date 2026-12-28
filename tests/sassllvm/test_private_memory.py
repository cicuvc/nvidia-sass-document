"""Per-thread alloca objects coexist with physical spill slots on sm_120."""
import struct
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack
from tools.cubin_reader import ELFReader, parse_eiattr


TABLE = (EXAMPLES / "private.ll").read_text()
EXPLICIT = (TABLE.replace("alloca [8 x i32], align 16", "alloca [8 x i32], align 16, addrspace(5)")
            .replace("ptr %table", "ptr addrspace(5) %table")
            .replace("ptr %cell", "ptr addrspace(5) %cell")
            .replace("ptr %src", "ptr addrspace(5) %src"))
LAYOUT = 'target datalayout = "e-p:64:64-p5:32:32-i64:64"\n' + EXPLICIT

COMPARE = """
define void @same(ptr %out, i64 %off) {
  %a = alloca i8, align 1
  %b = getelementptr i8, ptr %a, i64 %off
  %eq = icmp eq ptr %a, %b
  %v = zext i1 %eq to i32
  store i32 %v, ptr %out
  ret void
}
"""

PHI = """
define void @chase(ptr %out, i32 %x) {
entry:
  %a = alloca i16, i32 8, align 2
  %end = getelementptr i16, ptr %a, i32 8
  br label %loop
loop:
  %p = phi ptr [ %a, %entry ], [ %next, %loop ]
  %i = phi i32 [ %x, %entry ], [ %inc, %loop ]
  %n = trunc i32 %i to i16
  store i16 %n, ptr %p, align 2
  %inc = add i32 %i, 1
  %next = getelementptr i16, ptr %p, i32 1
  %done = icmp eq ptr %next, %end
  br i1 %done, label %exit, label %loop
exit:
  %last = getelementptr i16, ptr %end, i32 -1
  %odd = trunc i32 %x to i1
  %sel = select i1 %odd, ptr %a, ptr %last
  %v = load i16, ptr %sel, align 2
  %outv = sext i16 %v to i32
  store i32 %outv, ptr %out, align 4
  ret void
}
"""

# The local i8, vector and double cannot overlap. Static displacements refer
# to the ABI top even when the frame ends in padding.
MIXED = """
define void @mixed(ptr %out, i32 %x) {
  %small = alloca i8, align 1
  %vector = alloca <4 x i32>, align 16
  %wide = alloca double, align 8
  %v = trunc i32 %x to i8
  store volatile i8 %v, ptr %small, align 1
  store volatile <4 x i32> <i32 3, i32 4, i32 5, i32 6>, ptr %vector, align 16
  store volatile double -5.25, ptr %wide, align 8
  %loaded = load volatile <4 x i32>, ptr %vector, align 16
  %a = load volatile i8, ptr %small
  %b = sext i8 %a to i32
  %d = load volatile double, ptr %wide, align 8
  %p = getelementptr i8, ptr %out, i32 16
  %q = getelementptr i8, ptr %out, i32 24
  store <4 x i32> %loaded, ptr %out, align 16
  store double %d, ptr %p, align 8
  store i32 %b, ptr %q, align 4
  ret void
}
"""

TRANSFER = """
@lut = internal addrspace(4) constant [8 x i32]
  [i32 -11, i32 3, i32 55, i32 919, i32 -300, i32 6, i32 8, i32 9], align 16
declare void @llvm.memmove.p0.p0.i64(ptr, ptr, i64, i1 immarg)
declare void @llvm.memcpy.p0.p4.i64(ptr, ptr addrspace(4), i64, i1 immarg)
declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1 immarg)
define void @window(ptr %out, i64 %n) {
  %a = alloca [8 x i32], align 16
  %b = getelementptr i8, ptr %a, i64 4
  call void @llvm.memcpy.p0.p4.i64(ptr align 16 %a, ptr addrspace(4) align 16 @lut, i64 32, i1 0)
  call void @llvm.memmove.p0.p0.i64(ptr align 4 %b, ptr align 4 %a, i64 %n, i1 0)
  call void @llvm.memcpy.p0.p0.i64(ptr align 16 %out, ptr align 16 %a, i64 32, i1 0)
  ret void
}
"""


def private_moves(space, count="%n", volatile=False):
    # GEPs on both sides. An external pointer and a private array can use
    # identical AS0 types, or the front end can mark the latter as AS5.
    ptr = "ptr addrspace(5)" if space else "ptr"
    suffix = ", addrspace(5)" if space else ""
    vol = "true" if volatile else "false"
    moves = {(space, 0), (0, space)}
    decls = "\n".join(f"declare void @llvm.memmove.p{dst}.p{src}.i32("
                      f"{ptr if dst else 'ptr'}, {ptr if src else 'ptr'}, i32, i1 immarg)"
                      for dst, src in sorted(moves))
    return f"""
    target datalayout = "e-p:64:64-p5:32:32-i64:64"
    {decls}
    define void @staged(ptr %out, ptr %in, i32 %n) {{
      %a = alloca [288 x i8], align 16{suffix}
      %slot = getelementptr i8, {ptr} %a, i32 16
      %src = getelementptr i8, ptr %in, i32 32
      %dst = getelementptr i8, ptr %out, i32 16
      call void @llvm.memmove.p{space}.p0.i32({ptr} align 16 %slot,
        ptr align 16 %src, i32 {count}, i1 {vol})
      call void @llvm.memmove.p0.p{space}.i32(ptr align 16 %dst,
        {ptr} align 16 %slot, i32 {count}, i1 {vol})
      ret void
    }}
    """


def expected(seed, lanes):
    return pack("I", [(tid * ((tid + seed) & 7) + seed) & 0xffffffff for tid in range(lanes)])


class PrivateMemory(unittest.TestCase):
    def test_disjoint_moves(self):
        for space in (0, 5):
            for count in (237, "%n"):
                with self.subTest(space=space, count=count):
                    im = compile_ir(private_moves(space, count))
                    self.assertIn("LDL.128 ", im.sass)
                    self.assertIn("STL.128 ", im.sass)
                    self.assertIn("BRA ", im.sass)
        for layout, message in (("p5:16:16", "private pointer"),
                                ("p5:64:64:64:32", "pointer index")):
            with self.assertRaisesRegex(ValueError, message):
                select_ir(LAYOUT.replace("p5:32:32", layout))

    @GPU
    def test_stage_through_private(self):
        src, dst = bytes(range(256)) * 2, bytes([0xaa]) * 320
        for space in (0, 5):
            for count, volatile in (("%n", False), ("%n", True), (237, False)):
                ir = private_moves(space, count, volatile)
                for mode in ("default", "tuned"):
                    im = compile_ir(ir, schedule_mode=mode)
                    for n in ([0, 1, 15, 16, 17, 117, 256] if count == "%n" else [count]):
                        with self.subTest(space=space, n=n, volatile=volatile, mode=mode):
                            want = dst[:16] + src[32:32+n] + dst[16+n:]
                            self.assertEqual(launch(im, [dst, src, n]), [want, src])

    def test_spill_prefix(self):
        for ir in (TABLE, EXPLICIT, LAYOUT):
            for cap in (4, 32):
                image = compile_ir(ir, max_regs=cap, spill=True)
                a = image.allocation
                self.assertIn("LDCU ", image.sass)
                self.assertIn("+UR", image.sass)
                self.assertIn("-0x20]", image.sass)
                self.assertEqual(a.kernel.private_bytes, 32)
                self.assertEqual(bool(a.spills), cap == 4)
                for offset in a.spills.values():
                    self.assertLess(offset, -32)
                    self.assertLessEqual(-offset, a.frame_size)
                self.assertGreaterEqual(a.frame_size, 32)
                tags = dict(parse_eiattr(ELFReader(image.cubin).section(".nv.info")))
                self.assertEqual(struct.unpack("<II", tags[0x11])[1], a.frame_size)

    def test_layout(self):
        image = compile_ir(MIXED)
        self.assertIn("#pragma FRAME_SIZE(40)", image.sass)
        for name in ("STL.128", "LDL.128", "STL.U8", "LDL.S8", "LDL.64", "STL.64"):
            self.assertIn(name, image.sass)
        for offset in (1, 32, 40):
            self.assertEqual(image.sass.count(f"-{offset:#x}]"), 2)
        self.assertIn("LDL.S16", compile_ir(PHI).sass)
        self.assertIn("STL.128", compile_ir(TRANSFER).sass)

    def test_address_comparison(self):
        image = compile_ir(COMPARE)
        self.assertIn("ISETP.EQ.S64", image.sass)
        self.assertEqual(image.allocation.frame_size, 0)
        self.assertNotIn("frame.sp", image.allocation.kernel.regs)

    def test_simulated_spills(self):
        from sassllvm.editor import Session
        from sassllvm.editor_validation import ValidationError, find_semu

        try:
            find_semu()
        except ValidationError as error:
            self.skipTest(str(error))
        session = Session(select_ir(TABLE), max_regs=4, spill=True, allow_execution="semu")
        self.assertTrue(session.compiled.allocation.spills)
        case = {"block": [64], "args": [{"buffer": "out"}, {"int": 17}],
                "buffers": {"out": {"size": 256}}, "expected": {"out": expected(17, 64).hex()}}
        result = session.dispatch({"op": "validate", "base": session.revision, "cases": [case],
                                   "edits": [{"op": "order"}]})
        self.assertTrue(result["ok"], result)

    def test_promotion(self):
        ir = """define void @k(ptr %out, i32 %v) {
          %p = alloca i32
          store i32 %v, ptr %p
          %r = load i32, ptr %p
          store i32 %r, ptr %out
          ret void
        }"""
        self.assertEqual(compile_ir(ir).allocation.frame_size, 8)
        self.assertEqual(compile_ir(ir, prepare=True).allocation.frame_size, 0)
        self.assertEqual(compile_ir(ir.replace("store i32 %v", "store volatile i32 %v"),
                                    prepare=True).allocation.frame_size, 8)

    def test_reject(self):
        for code, message in [
            ("%a = alloca i32, i32 %n", "fixed entry alloca"),
            ("%a = alloca i32, align 32", "alignment"),
            ("%a = alloca [524289 x i8]", "512 KiB"),
            ("%a = alloca [262145 x i8]\n%b2 = alloca [262145 x i8]", "512 KiB"),
            ("%a = alloca i32\nstore ptr %a, ptr %out", "escape"),
            ("%a = alloca i32\n%r = ptrtoint ptr %a to i64", "escaping"),
            ("%a = alloca i32\n%r = select i1 %b, ptr %a, ptr %out", "mixed alloca"),
            ("%a = alloca i32\n%r = load atomic i32, ptr %a monotonic, align 4", "atomics"),
            ("%r = load i32, ptr addrspace(5) null", "derived from an alloca"),
        ]:
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, message):
                select_ir(f"""define void @bad(ptr %out, i32 %n) {{
                  %b = trunc i32 %n to i1
                  {code}
                  ret void
                }}""")

    @GPU
    def test_three_uniform_words(self):
        for ir, args, block, want in (
            (TABLE, [bytes(128), 19], 32, expected(19, 32)),
            (MIXED, [bytes(28), 255], 1, struct.pack("<4idi", 3, 4, 5, 6, -5.25, -1)),
            (TRANSFER, [bytes(32), 16], 1, pack("i", [-11, -11, 3, 55, 919, 6, 8, 9])),
        ):
            image = compile_ir(ir, max_regs=6, spill=True, reserved={"UR": tuple(range(3, 80))})
            self.assertTrue(image.allocation.spills)
            self.assertEqual(launch(image, args, block=block), [want])

    @GPU
    def test_indexed(self):
        for ir in (TABLE, EXPLICIT, LAYOUT):
            for cap in (4, 32):
                for mode in ("default", "tuned"):
                    image = compile_ir(ir, max_regs=cap, spill=True, schedule_mode=mode)
                    for seed in (0, 7, 0xfffffff1):
                        self.assertEqual(launch(image, [bytes(1536), seed], block=384),
                                         [expected(seed, 384)])

    @GPU
    def test_widths(self):
        image = compile_ir(COMPARE)
        for offset in (0, 1, 1 << 32, 3 << 32):
            self.assertEqual(launch(image, [bytes(4), offset]), [pack("I", [int(offset == 0)])])
        for mode in ("default", "tuned"):
            image = compile_ir(MIXED, schedule_mode=mode)
            self.assertEqual(launch(image, [bytes(28), 255]),
                             [struct.pack("<4idi", 3, 4, 5, 6, -5.25, -1)])
            image = compile_ir(PHI, schedule_mode=mode)
            for x in (1, 10, 32766, 65535):
                y = (x + (0 if x & 1 else 7)) & 65535
                self.assertEqual(launch(image, [bytes(4), x]),
                                 [pack("i", [y if y < 32768 else y - 65536])])

    @GPU
    def test_move(self):
        data = pack("i", [-11, 3, 55, 919, -300, 6, 8, 9])
        for mode in ("default", "tuned"):
            image = compile_ir(TRANSFER, schedule_mode=mode)
            for size in [0, 1, 4, 7, 8, 17, 27, 28]:
                want = data[:4] + data[:size] + data[4+size:]
                self.assertEqual(launch(image, [bytes(32), size]), [want])
