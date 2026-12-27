"""Global and shared vector writes with original scalar-store ordering."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack
from test_shared_loads import planes


def stores(*, align=16, space=0, barrier="", offset=4, qualifier="", pin="", source=""):
    ptr = "ptr addrspace(1)" if space else "ptr"
    data = """
      %a = add i32 %t, 13
      %b = mul i32 %t, 23
      %c = xor i32 %t, 57
    """ if not source else """
      %v = load <4 x i32>, ptr %in, align 16
      %a = extractelement <4 x i32> %v, i32 0
      %b = extractelement <4 x i32> %v, i32 1
      %c = extractelement <4 x i32> %v, i32 2
      %d = extractelement <4 x i32> %v, i32 3
    """
    return f"""
    {TID}
    define void @write4({ptr} align {align} %out{", ptr %in" if source else ""}) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %p = getelementptr <4 x i32>, {ptr} %out, i32 %t
      %p1 = getelementptr i8, {ptr} %p, i64 {offset}
      %p2 = getelementptr i8, {ptr} %p, i64 8
      %p3 = getelementptr i8, {ptr} %p, i64 12
      {data}
      store i32 %a, {ptr} %p, align 4
      {barrier}
      store {qualifier} i32 %b, {ptr} %p1, align 4
      store i32 %c, {ptr} %p2, align 4
      {"" if source else "%d = sub i32 %t, 349" + pin}
      store i32 %d, {ptr} %p3, align 4
      ret void
    }}
    !0 = !{{!"R20"}}
    """


class WideStores(unittest.TestCase):
    def test_grouping(self):
        for opts, widths in [
                ({}, (1, 0, 0)), (dict(align=8), (0, 2, 0)),
                (dict(align=4), (0, 0, 4)), (dict(offset=0), (0, 1, 2)),
                (dict(offset=4+(1 << 32)), (0, 1, 2)),
                (dict(qualifier="volatile"), (0, 1, 2)),
                (dict(pin=", !sass.bind !0"), (0, 1, 2)),
                (dict(barrier='call void asm sideeffect "NOP;", "~{memory}"()'), (0, 1, 2)),
                (dict(barrier="fence seq_cst"), (0, 1, 2)),
                (dict(barrier="%y = load volatile i32, ptr %p1"), (0, 1, 2))]:
            with self.subTest(opts=opts):
                sass = compile_ir(stores(**opts)).sass
                self.assertEqual(tuple(sass.count("STG.E" + s)
                                       for s in (".128 ", ".64 ", " ")), widths)
        self.assertNotIn("STG.E.128", compile_ir(stores().replace("i32 %b,", "i32 %a,")).sass)
        self.assertIn("STS.128", compile_ir(planes()).sass)
        self.assertEqual(compile_ir(planes(bias=2)).sass.count("STS.64"), 2)

    def test_whole_tuple(self):
        im = compile_ir(stores(source="load"))
        self.assertIn("STG.E.128", im.sass)
        self.assertIn("LDG.E.128", im.sass)
        self.assertNotIn("MOV ", im.sass)

    @GPU
    def test_delayed_store(self):
        for align in (4, 8, 16):
            for space in (0, 1):
                for mode in ("default", "tuned"):
                    with self.subTest(align=align, space=space, mode=mode):
                        im = compile_ir(stores(align=align, space=space), schedule_mode=mode)
                        expected = [v for t in range(128) for v in (t+13, t*23, t^57, t-349)]
                        out = launch(im, [bytes(2048)], block=128)[0]
                        self.assertEqual(out, pack("i", expected))

    @GPU
    def test_interleaved_load_and_overwrite(self):
        # The load must see the original second word, even if this aliases.
        ir = stores(barrier="%old = load i32, ptr %p1").replace(
            "%d = sub i32 %t, 349", "%d = sub i32 %old, 349")
        im = compile_ir(ir)
        self.assertNotIn("STG.E.128", im.sass)
        expected = [v for t in range(128) for v in (t+13, t*23, t^57, 4*t+1-349)]
        out = launch(im, [pack("i", list(range(512)))], block=128)[0]
        self.assertEqual(out, pack("i", expected))
