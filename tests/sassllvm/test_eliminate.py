"""Dominance and operand constraints in post-selection CSE."""
import random
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import GPU, launch, map_ir, pack
from test_refine import reference


def repeat(bound=False):
    return """
    define void @repeat(ptr %dest, i32 %x) {
      %a = mul i32 %x, 123TAG0
      store volatile i32 %a, ptr %dest
      %b = mul i32 %x, 123TAG1
      store volatile i32 %b, ptr %dest
      ret void
    }
    !0 = !{!"R6"}
    !1 = !{!"R8"}
    """.replace("TAG0", ", !sass.bind !0" if bound else "").replace(
            "TAG1", ", !sass.bind !1" if bound else "")


CHAIN = map_ir("float", """
    %q = fdiv float %x, %y
    %s = fdiv float %q, %y
    %r = fdiv float %s, %y
""")


class Expressions(unittest.TestCase):
    def test_repeated_product_and_pins(self):
        plain = compile_ir(repeat())
        self.assertEqual(plain.sass.count("IMAD "), 1)
        self.assertEqual(plain.sass.count("STG.E "), 2)
        bound = compile_ir(repeat(True)).sass
        self.assertIn("IMAD R6,", bound)
        self.assertIn("IMAD R8,", bound)

    def test_separate_observable_reads(self):
        ir = """
        define void @read(ptr %dest, ptr %src) {
          %a = load volatile i32, ptr %src
          %b = load volatile i32, ptr %src
          %c = add i32 %a, %b
          store i32 %c, ptr %dest
          ret void
        }
        """
        self.assertEqual(compile_ir(ir).sass.count("LDG.E "), 2)

    def test_dominating_seed_and_disjoint_slow_paths(self):
        k = select_ir(CHAIN)
        # Every fast head is executed unconditionally. The three fallbacks
        # are siblings and cannot reuse each other's intermediate registers.
        self.assertEqual(sum(i.origin == "MUFU_RCP" for i in k.instructions), 1)
        self.assertEqual(sum(i.origin == "RCP64H" for i in k.instructions), 3)

    @GPU
    def test_chain_execution(self):
        rng = random.Random(455)
        xs = [rng.randrange(0x00800000, 0x7f800000) | ((i % 2) << 31) for i in range(512)]
        ys = [rng.randrange(0x3e800000, 0x40ffffff) | ((i & 2) << 30) for i in range(512)]
        expected = []
        for x, y in zip(xs, ys):
            for _ in range(3):
                x = reference("float", "fdiv", x, y, False)
            expected.append(x)
        for mode in ("default", "tuned"):
            image = compile_ir(CHAIN, schedule_mode=mode)
            out = launch(image, [bytes(2048), pack("I", xs), pack("I", ys)], block=512)[0]
            self.assertEqual(out, pack("I", expected))


if __name__ == "__main__":
    unittest.main()
