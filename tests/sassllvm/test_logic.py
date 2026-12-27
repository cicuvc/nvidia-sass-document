"""Three-source integer selection, table permutations and explicit cut points."""
from dataclasses import replace
import itertools
import operator
import random
import re
import unittest

from sassllvm import compile_ir, compile_kernel, select_ir
from sassllvm.integer import _lookup
from test_codegen_gpu import GPU, launch, map_ir, pack


def mux(width, third=None):
    ty = f"i{width}"
    convert = {8: "trunc", 16: "trunc", 32: "", 64: "zext"}[width]
    arg = third if third is not None else ("%z" if convert else "%t")
    cast = f"%z = {convert} i32 %t to {ty}" if convert and third is None else ""
    return map_ir(ty, f"""
      {cast}
      %nx = xor {ty} %x, -1
      %left = and {ty} %x, %y
      %right = and {ty} %nx, {arg}
      %r = or {ty} %left, %right
    """)


def alternative(kernel):
    def choose(inst):
        if inst.origin.startswith(("LUT3", "PLUT3")) and inst.alternatives:
            return replace(inst, text=inst.alternatives[0], alternatives=())
        return inst
    return replace(kernel, blocks=tuple(replace(b, instructions=tuple(map(choose, b.instructions)))
                                        for b in kernel.blocks))


class Logic(unittest.TestCase):
    def test_mux_and_constant_slot(self):
        for w in (8, 16, 32, 64):
            kernel = select_ir(mux(w))
            inst, = [i for i in kernel.instructions if "LOP3" in i.text]
            self.assertIn("0xca,", inst.text)
            self.assertEqual(len(inst.uses), 3)
            self.assertEqual(len(inst.alternatives), 1)
            self.assertEqual(inst.text.count("LOP3"), 2 if w == 64 else 1)
        image = compile_ir(mux(32, 97))
        self.assertNotIn("MOV32I", image.sass)
        self.assertRegex(image.sass, r"LOP3.LUT R\d+, R\d+, 0x61, R\d+, 0xac, !PT")
        unary = compile_ir(map_ir("i32", "%r = xor i32 %x, -1")).sass
        self.assertNotIn("MOV32I", unary)
        self.assertIn("RZ, RZ, 0xf,", unary)

    def test_all_alternative_tables(self):
        for table in range(256):
            _, _, (alt,) = _lookup("LUT3", ("A", "B", "C"), table)
            swapped = int(re.search("0x[0-9a-f]+", alt)[0], 16)
            for a, b, c in itertools.product(range(2), repeat=3):
                self.assertEqual((table >> (4*a+2*b+c)) & 1, (swapped >> (4*c+2*b+a)) & 1)

    def test_do_not_fold_through_bindings_or_other_users(self):
        body = mux(32).replace("and i32 %x, %y", "and i32 %x, %y, !sass.bind !0")
        kernel = select_ir(body + '\n!0 = !{!"R12"}')
        self.assertEqual(len([i for i in kernel.instructions if "LOP3" in i.text]), 2)
        self.assertIn("LOP3.LUT R12,", compile_kernel(kernel).sass)
        extra = map_ir("i32", """%a = add i32 %x, %t
            %b = add i32 %a, %y
            %r = xor i32 %a, %b""")
        self.assertNotIn("IADD3 ", compile_ir(extra).sass)

    def test_three_way_add(self):
        for a, b, c in (("%x", "%y", "131"), ("131", "%x", "%y"), ("%x", "131", "%y")):
            body = map_ir("i32", f"%a = add i32 {a}, {b}\n %r = add i32 {c}, %a")
            code = compile_ir(body).sass
            self.assertNotIn("MOV32I", code)
            self.assertRegex(code, r"IADD3 R\d+, R\d+, 0x83, R\d+")
        inner_mul = map_ir("i32", "%a = mul i32 %x, %t\n %b = add i32 %a, %y\n %r = add i32 %b, 7")
        self.assertIn("IMAD ", compile_ir(inner_mul).sass)

    @GPU
    def test_mux_both_variants(self):
        for w, fmt in ((8, "B"), (16, "H"), (32, "I"), (64, "Q")):
            rng = random.Random(4901*w)
            xs, ys = ([rng.getrandbits(w) for _ in range(128)] for _ in range(2))
            for imm in (None, 97):
                kernel = select_ir(mux(w, imm))
                want = [(x & y) | (~x & (i if imm is None else imm))
                        for i, (x, y) in enumerate(zip(xs, ys))]
                for k in (kernel, alternative(kernel)):
                    image = compile_kernel(k, schedule_mode="tuned")
                    got = launch(image, [bytes(w*16), pack(fmt, xs), pack(fmt, ys)], block=128)[0]
                    self.assertEqual(got, pack(fmt, want))

    @GPU
    def test_mixed_tables(self):
        rng = random.Random(2718)
        xs, ys = ([rng.getrandbits(32) for _ in range(128)] for _ in range(2))
        args = [bytes(512), pack("I", xs), pack("I", ys)]
        ops = {"and": operator.and_, "or": operator.or_, "xor": operator.xor}
        for a, b, c in itertools.product(ops, repeat=3):
            kernel = select_ir(map_ir("i32", f"""
              %p = {a} i32 %t, %y
              %q = {b} i32 %x, %y
              %r = {c} i32 %q, %p
            """))
            site, = [v for v in kernel.instructions if v.origin == "LUT3"]
            want = [ops[c](ops[b](x, y), ops[a](i, y)) for i, (x, y) in enumerate(zip(xs, ys))]
            got = launch(compile_kernel(kernel), args, block=128)[0]
            self.assertEqual(got, pack("I", want), (a, b, c, site))
        pred = select_ir(map_ir("i32", """
             %a = icmp ult i32 %x, %y
             %b = icmp ult i32 %t, 63
             %c = icmp sgt i32 %x, 0
             %d = and i1 %a, %b
             %e = xor i1 %d, %c
             %r = zext i1 %e to i32
        """))
        self.assertEqual(sum(i.origin == "PLUT3" for i in pred.instructions), 1)
        want = [((x < y) & (i < 63)) ^ (0 < x < 2**31) for i, (x, y) in enumerate(zip(xs, ys))]
        for k in (pred, alternative(pred)):
            self.assertEqual(launch(compile_kernel(k), args, block=128)[0], pack("I", want))
        add = map_ir("i32", "%a = add i32 %x, %y\n %r = add i32 %a, 131")
        self.assertEqual(launch(compile_ir(add), args, block=128)[0],
                         pack("I", [(x+y+131) & 0xffffffff for x, y in zip(xs, ys)]))
