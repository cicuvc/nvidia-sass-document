"""Warp exchange and reduction. Compare every lane, including predicate outputs."""
import functools
import operator
import unittest

import assembler
from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, TID, launch, pack


def lanes(decls, body):
    return f"""
    {TID}
    {decls}
    define void @warp(ptr %out, i32 %other) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %i = zext i32 %t to i64
      %p = getelementptr i32, ptr %out, i64 %i
      %lane = and i32 %t, 31
      {body}
      store i32 %r, ptr %p, align 4
      ret void
    }}
    """


def shuffle(mode, delta, bound):
    name = f"llvm.nvvm.shfl.sync.{mode}.i32p"
    return lanes(f"declare {{ i32, i1 }} @{name}(i32, i32, i32, i32)", f"""
      %s = call {{ i32, i1 }} @{name}(i32 -1, i32 %t, i32 {delta}, i32 {bound})
      %x = extractvalue {{ i32, i1 }} %s, 0
      %ok = extractvalue {{ i32, i1 }} %s, 1
      %tag = select i1 %ok, i32 0, i32 256
      %r = add i32 %tag, %x
    """)


class WarpSelection(unittest.TestCase):
    def test_match_waits(self):
        for consumer in ("SEL R5, R1, R2, P4", "IADD R5, PT, R0, R1"):
            source = f"MATCH.ALL.U64 P4, R0, {{R2,R3}}; {consumer}; EXIT;"
            machine = assembler.import_sass(source).schedule()
            machine.verify_schedule()
            match, use, _ = machine.instructions
            self.assertEqual(set(match.reads), {("GPR", 2), ("GPR", 3)})
            self.assertEqual(set(match.writes), {("GPR", 0), ("PRED", 4)})
            self.assertIn(match.complete_controls().wr_sb, use.complete_controls().req_bits)

    def test_membermask(self):
        s = shuffle("bfly", "1", "31")
        with self.assertRaisesRegex(ValueError, "full-warp"):
            select_ir(s.replace("i32 -1", "i32 65535"))
        with self.assertRaisesRegex(ValueError, "full-warp"):
            select_ir(s.replace("i32 -1", "i32 %other"))

    def test_shuffle_immediates(self):
        image = compile_ir((EXAMPLES / "warp_sum.ll").read_bytes())
        self.assertEqual(image.sass.count("SHFL.BFLY PT"), 5)
        self.assertEqual(image.sass.count(", 0x1f;"), 5)
        self.assertNotIn("MOV32I", image.sass)
        image = compile_ir(shuffle("idx", "%lane", "%other"))
        self.assertIn("SHFL.IDX P", image.sass)


@GPU
class WarpGPU(unittest.TestCase):
    def check(self, source, expected, arg=0):
        for mode in ("default", "tuned"):
            image = compile_ir(source, schedule_mode=mode)
            result = launch(image, [bytes(4*len(expected)), arg], block=len(expected))
            self.assertEqual(result[0], pack("I", [x & 0xffffffff for x in expected]), image.sass)

    def test_shuffle(self):
        for mode, delta, bound, other, index in [
            ("bfly", "8", "31", 0, lambda t: t ^ 8),
            ("idx", "5", "31", 0, lambda t: 5),
            ("idx", "%lane", "%other", 31, lambda t: t),
            ("down", "%other", "31", 4, lambda t: t+4),
            ("up", "7", "0", 0, lambda t: t-7),
            ("down", "9", "31", 0, lambda t: t+9),
        ]:
            def oracle(t):
                nxt = index(t % 32)
                return (t & ~31) + nxt if 0 <= nxt < 32 else 256+t
            with self.subTest(mode=mode, delta=delta):
                self.check(shuffle(mode, delta, bound), [oracle(t) for t in range(128)], other)

    def test_float_sum(self):
        values = [(i-63)*0.25 for i in range(256)]
        expected = []
        for i in range(0, len(values), 32):
            expected += [sum(values[i:i+32])] * 32
        for mode in ("default", "tuned"):
            image = compile_ir((EXAMPLES / "warp_sum.ll").read_bytes(), schedule_mode=mode)
            out = launch(image, [bytes(1024), pack("f", values)], block=256)[0]
            self.assertEqual(out, pack("f", expected))

    def test_vote(self):
        for mode, expected in [("any", 1), ("all", 0), ("uni", 0), ("ballot", 0x7ff)]:
            ty = "i32" if mode == "ballot" else "i1"
            name = f"llvm.nvvm.vote.{mode}.sync"
            source = lanes(f"declare {ty} @{name}(i32, i1)", f"""
                %pred = icmp ult i32 %lane, 11
                %v = call {ty} @{name}(i32 -1, i1 %pred)
                {"%r = add i32 %v, 0" if ty == "i32" else "%r = zext i1 %v to i32"}
            """)
            with self.subTest(mode=mode):
                self.check(source, [expected] * 128)

    def test_active_mask(self):
        source = lanes("declare i32 @llvm.nvvm.activemask()\n"
                       "declare void @llvm.nvvm.bar.warp.sync(i32)", """
            call void @llvm.nvvm.bar.warp.sync(i32 -1)
            %r = call i32 @llvm.nvvm.activemask()
        """)
        self.check(source, [0xffffffff] * 64 + [0x1f] * 5)

    def test_redux(self):
        for op, fn in [("min", min), ("max", max), ("umin", min), ("umax", max),
                       ("add", operator.add), ("or", operator.or_), ("and", operator.and_),
                       ("xor", operator.xor)]:
            name = f"llvm.nvvm.redux.sync.{op}"
            source = lanes(f"declare i32 @{name}(i32, i32)", f"""
                %v = sub i32 %t, 13
                %r = call i32 @{name}(i32 %v, i32 -1)
            """)
            values = [i-13 for i in range(128)]
            if op.startswith("u"):
                values = [v & 0xffffffff for v in values]
            expected = [functools.reduce(fn, values[t & ~31:(t & ~31)+32]) for t in range(128)]
            with self.subTest(op=op):
                self.check(source, expected)

    def test_match(self):
        for width in (32, 64):
            value = "%v = add i32 %k, 0" if width == 32 else "%v = zext i32 %k to i64"
            source = lanes(f"declare i32 @llvm.nvvm.match.any.sync.i{width}(i32, i{width})", f"""
                %k = and i32 %lane, 3
                {value}
                %r = call i32 @llvm.nvvm.match.any.sync.i{width}(i32 -1, i{width} %v)
            """)
            with self.subTest(width=width):
                self.check(source, [0x11111111 << (t % 4) for t in range(128)])
            name = f"llvm.nvvm.match.all.sync.i{width}p"
            source = lanes(f"declare {{i32, i1}} @{name}(i32, i{width})", f"""
                %k = and i32 %lane, %other
                {value}
                %pair = call {{i32, i1}} @{name}(i32 -1, i{width} %v)
                %mask = extractvalue {{i32, i1}} %pair, 0
                %ok = extractvalue {{i32, i1}} %pair, 1
                %r = select i1 %ok, i32 %mask, i32 42
            """)
            self.check(source, [42] * 128, 1)
            self.check(source, [0xffffffff] * 128, 0)


if __name__ == "__main__":
    unittest.main()
