"""Binary64 midpoint checks under simultaneous GPR and predicate pressure."""

import os
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, pack
from test_double_rounding import SIGN, quotients, roots
from test_refine import kernel


# All layouts leave just P0–P2. Keep long live ranges as well as an order
# chosen for low pressure, and exercise both register and stack recovery.
LAYOUTS = (
    (6, "source", "default", False, False),
    (6, "pressure", "tuned", False, True),
    (8, "default", "tuned", True, True),
    (12, "reuse", "default", False, "balanced"),
)


@GPU
@unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "long allocation matrix")
class DoublePressure(unittest.TestCase):
    def test_spilled_midpoints(self):
        seen = set()
        for operation, generate in (("fdiv", quotients), ("sqrt", roots)):
            cases = list(generate())
            if operation == "fdiv":
                cases += [(x | SIGN, y, z | SIGN) for x, y, z in cases]
            cases += cases[:(-len(cases)) % 256]
            x, y, gold = (pack("Q", column) for column in zip(*cases))
            ir = kernel("double", operation, grid=True)
            for n, order, mode, remat, reuse in LAYOUTS:
                with self.subTest(operation=operation, n=n, order=order, mode=mode):
                    image = compile_ir(ir, order_strategy=order, schedule_mode=mode,
                                       max_regs=n, reserved={"P": (3, 4, 5, 6)},
                                       rematerialize=remat, spill=True, reuse=reuse,
                                       uniform=n == 8, bank_aware=n != 8)
                    a = image.allocation
                    self.assertLessEqual(a.usage["R"], n)
                    self.assertLessEqual(a.usage["P"], 3)
                    for feature in ("spills", "predicate_spills", "rematerialized"):
                        if getattr(a, feature):
                            seen.add(feature)
                    result, x_after, y_after = launch(image, [bytes(len(gold)), x, y],
                                                      block=256, grid=len(cases) // 256)
                    self.assertEqual((x_after, y_after), (x, y))
                    if result != gold:
                        offset = next(i for i in range(0, len(gold), 8)
                                      if result[i:i+8] != gold[i:i+8])
                        left, right, want = cases[offset // 8]
                        got = int.from_bytes(result[offset:offset+8], "little")
                        self.fail(f"{left:#x}, {right:#x} got {got:#x}, expected {want:#x}")
        self.assertEqual(seen, {"spills", "predicate_spills", "rematerialized"})
