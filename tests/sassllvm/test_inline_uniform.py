"""Typed uniform inputs, outputs, fixed groups and declared inline scratch."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack


def source(asm="UIADD3 $0, $1, 0x17, URZ;", constraints="=u,u", *,
           ty="i32", before="", value="%arg", attr="", pin=""):
    return f"""
    {TID}
    define void @k(ptr %out, {ty} {pin} %arg) {attr} {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %p = getelementptr {ty}, ptr %out, i32 %t
      {before}
      %r = call {ty} asm sideeffect "{asm}", "{constraints}"({ty} {value})
      store {ty} %r, ptr %p
      ret void
    }}
    """


SWAP = "UMOV ${0:0}, ${1:1}; UMOV ${0:1}, ${1:0};"
SCRATCH = "R2UR UR1, $1; UIADD3 UR1, UR1, 0x17, URZ; MOV $0, UR1;"


class InlineUniform(unittest.TestCase):
    def test_materialization(self):
        fixed = compile_ir(source(constraints="={UR2},{UR0}"))
        self.assertIn("LDCU UR0, #param(arg1)", fixed.sass)
        self.assertIn("UIADD3 UR2, UR0", fixed.sass)
        self.assertNotIn("R2UR", fixed.sass)
        self.assertNotIn(fixed.allocation.bindings["desc"], (0, 2))
        pinned = compile_ir(source(pin='"sass.bind"="R10"'))
        self.assertRegex(pinned.sass, r"R2UR UR\d+, R10")
        literal = compile_ir(source(value="9"))
        self.assertRegex(literal.sass, r"UMOV UR\d+, 0x9;")
        scratch = compile_ir(source(SCRATCH, "=&r,r,~{UR1}"))
        self.assertIn("R2UR UR1,", scratch.sass)
        self.assertNotEqual(scratch.allocation.bindings["desc"], 0)

    def test_fixed_scope_and_conflicts(self):
        # One fixed input word serves both regions with different values.
        reuse = source(constraints="=u,{UR8}").replace(
            "store i32 %r,", """
            %s = call i32 asm sideeffect "UIADD3 $0, $1, 0x1, URZ;", "=u,{UR8}"(i32 7)
            %sum = add i32 %s, %r
            store i32 %sum,""")
        image = compile_ir(reuse)
        self.assertIn("LDCU UR8,", image.sass)
        self.assertIn("UMOV UR8,", image.sass)
        for ir in (source(constraints="=u,{UR80}"),
                   source(SWAP, "=u,{UR3}", ty="i64"),
                   source(ty="i16"), source(SCRATCH, "=&r,r"),
                   source("MOV $0, UR1;", "=r,r,~{UR1}"),
                   source(constraints="={UR4},u", attr='"sass.reserve"="UR4"')):
            with self.subTest(ir=ir):
                with self.assertRaises(ValueError):
                    compile_ir(ir)

    @GPU
    def test_device(self):
        x = 0xdeadbeef
        z = 0x0123456789abcdef
        cases = [(source(constraints=c), "I", x, x + 23)
                 for c in ("=u,u", "=u,0", "={UR4},0", "={UR72},{UR79}")]
        cases += [
            (source(before="%v = add i32 %arg, 2", value="%v"), "I", x, x + 25),
            (source(SCRATCH, "=&r,r,~{UR1}"), "I", x, x + 23),
            (source(SWAP, "=&u,u", ty="i64"), "Q", z, 0x89abcdef01234567),
            (source(SWAP, "=&{UR4},{UR0}", ty="i64"), "Q", z, 0x89abcdef01234567),
            (source("UMOV.64 $0, $1;", "=u,u", ty="i64"), "Q", z, z),
            (source("UMOV.64 $0, $1;", "=u,u", ty="i64", value=str(z)), "Q", z, z),
        ]
        for ir, fmt, value, want in cases:
            ref = pack(fmt, [want] * 128)
            for mode in ("default", "tuned"):
                with self.subTest(ir=ir, mode=mode):
                    im = compile_ir(ir, schedule_mode=mode, uniform=mode == "tuned")
                    got = launch(im, [bytes(len(ref)), value], block=128)[0]
                    self.assertEqual(got, ref)


if __name__ == "__main__":
    unittest.main()
