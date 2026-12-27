"""Exercise pressure-driven live-range splitting and generated spill code."""

import os
import unittest
from dataclasses import replace
from itertools import product

from sassllvm.allocation import AllocationError, RegisterPressureError, allocate
from sassllvm.compiler import compile_ir, select_ir
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import order
from sassllvm.pipeline import compile_kernel


def pressure(*, partial=False, extra=()):
    regs = {v: Reg() for v in ("x", "a", "b")}
    insts = [
        Inst("first", "MOV32I $0,5", ("x",), remat=True),
        Inst("second", "MOV32I $0,6", ("a",)),
        Inst("third", "MOV32I $0,7", ("b",)),
        Inst("pair", "IADD RZ,PT,$0,$1", uses=("a", "b")),
    ]
    if partial:
        regs["p"] = Reg("P")
        insts.extend([
            Inst("cmp", "ISETP.EQ.AND $0,PT,RZ,RZ,PT", ("p",)),
            Inst("update", "@!$1 MOV32I $0,99", ("x",), ("p", "x")),
        ])
    insts.extend([
        Inst("twice", "IADD RZ,PT,$0,$1", uses=("x", "x")),
        Inst("again", "MOV RZ,$0", uses=("x",)),
        *extra,
        Inst("end", "EXIT", effect="branch"),
    ])
    return Kernel("probe", (), regs, (Block("entry", tuple(insts)),))


class SplitTests(unittest.TestCase):
    def test_llvm_constraints_survive_rewriting(self):
        kernel = replace(pressure(), pins=(("a", 1),), reserved=(("R", 0), ("UR", 0)),
                         aliases=(("a", "left"),))
        for remat in (False, True):
            result = allocate(kernel, max_regs=4, reserved={"R": (2,)}, pins={"b": 3},
                              rematerialize=remat, spill=True)
            self.assertEqual(result.kernel.pins, kernel.pins)
            self.assertEqual(result.kernel.reserved, kernel.reserved)
            self.assertEqual(result.kernel.aliases, kernel.aliases)
            self.assertEqual(result.bindings["a"], 1)
            self.assertEqual(result.bindings["b"], 3)
            self.assertEqual(bool(result.rematerialized), remat)
            if not remat:
                self.assertEqual(result.bindings["spill.sp"], 1)
        with self.assertRaisesRegex(AllocationError, "a.*LLVM binding"):
            allocate(kernel, pins={"a": 3})
        with self.assertRaisesRegex(AllocationError, "a.*reservation"):
            allocate(kernel, reserved={"R": (1,)})

    def test_explicit_opt_in(self):
        kernel = pressure()
        self.assertIs(allocate(kernel, rematerialize=True, spill=True).kernel, kernel)
        with self.assertRaises(RegisterPressureError):
            allocate(kernel, max_regs=2)
        with self.assertRaises(RegisterPressureError):
            allocate(kernel, pins={"x": 0}, max_regs=2, rematerialize=True)
        with self.assertRaises(RegisterPressureError):
            allocate(kernel, max_regs=1, rematerialize=True, spill=True)

    def test_one_clone_per_user_not_per_operand(self):
        kernel = pressure()
        image = compile_kernel(kernel, max_regs=2, rematerialize=True, spill=True)
        a = image.allocation
        self.assertEqual(a.rematerialized, ("x",))
        self.assertEqual(a.frame_size, 0)
        self.assertEqual(a.spills, {})
        self.assertNotIn("FRAME_SIZE", image.sass)
        self.assertEqual(a.pressure["R"], 2)
        self.assertEqual(image.ids.count("first"), 1)
        self.assertEqual(image.sass.count(",5;"), 2)
        use = next(i for i in a.kernel.instructions if i.id == "twice")
        self.assertEqual(use.uses[0], use.uses[1])
        self.assertEqual(kernel, pressure())

    def test_preserve_predicated_update(self):
        kernel = pressure(partial=True)
        image = compile_kernel(kernel, pins={"a": 0, "b": 1}, max_regs=2,
                               rematerialize=True, spill=True)
        a = image.allocation
        self.assertEqual(a.spills, {"x": -4})
        self.assertEqual(a.frame_size, 8)
        self.assertEqual(a.rematerialized, ())
        insts = a.kernel.instructions
        n = next(i for i, inst in enumerate(insts) if inst.id == "update")
        self.assertEqual(insts[n - 1].origin, "reload x")
        self.assertEqual(insts[n + 1].origin, "spill x")
        self.assertEqual(insts[n].uses[1], insts[n].defs[0])
        self.assertIn("#pragma FRAME_SIZE(8)", image.sass)
        self.assertEqual(image.sass.count("STL ["), 2)
        self.assertEqual(image.sass.count("LDL "), 3)

    def test_refuse_uncoordinated_frame(self):
        existing = Inst("manual", "LDL RZ,[RZ+0xfffdc0]", effect="inline")
        with self.assertRaisesRegex(AllocationError, "manual.*spill frame"):
            allocate(pressure(extra=(existing,)), max_regs=2, spill=True)

    def test_reuse_nonoverlapping_slots(self):
        insts, regs, pins = [], {}, {}
        for i in range(3):
            x, a, b = (f"{v}{i}" for v in "xab")
            regs.update({x: Reg(), a: Reg(), b: Reg()})
            pins.update({a: 0, b: 1})
            insts.extend([
                Inst(x, "MOV32I $0,1", (x,)),
                Inst(a, "MOV32I $0,2", (a,)),
                Inst(b, "MOV32I $0,3", (b,)),
                Inst(f"pair{i}", "IADD RZ,PT,$0,$1", uses=(a, b)),
                Inst(f"use{i}", "MOV RZ,$0", uses=(x,)),
            ])
        kernel = Kernel("slots", (), regs, (Block("b", tuple(insts)),))
        a = allocate(kernel, max_regs=2, pins=pins, spill=True)
        self.assertEqual(a.spills, {"x0": -4, "x1": -4, "x2": -4})
        self.assertEqual(a.frame_size, 8)


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sass-llc and sm_120")
class SplitGPU(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "384-config GPU matrix")
    def test_option_matrix(self):
        from test_codegen_gpu import EXAMPLES, launch, pack

        count, n = 4096, 3937
        a = pack("f", [1.5 * i for i in range(count)])
        b = pack("f", [i - 6 for i in range(count)])
        init = b"\xab" * (4 * count)
        expected = pack("f", [2.5 * i - 6 for i in range(n)]) + init[4*n:]
        fib = [0, 1]
        for _ in range(126):
            fib.append((fib[-2] + fib[-1]) & 0xffffffff)
        cases = (
            ("vadd", [init, a, b, n], 128, 32, expected),
            ("loop", [bytes(512)], 128, 1, pack("I", fib)),
            ("inline", [bytes(4), 13, 7], 1, 1, pack("I", [(13 + 7) * 7 + 7 + 13])),
        )
        for name, args, block, grid, want in cases:
            selected = select_ir((EXAMPLES / (name + ".ll")).read_bytes())
            switches = product(("default", "tuned"), *[(False, True)] * 4, (3, 4, 6, 8))
            for mode, reorder, reuse, bank, remat, budget in switches:
                options = dict(schedule_mode=mode, reuse=reuse, bank_aware=bank,
                               rematerialize=remat, max_regs=budget, spill=True)
                with self.subTest(kernel=name, reorder=reorder, **options):
                    image = compile_kernel(order(selected) if reorder else selected, **options)
                    self.assertLessEqual(image.allocation.usage["R"], budget)
                    for _ in range(2):
                        self.assertEqual(launch(image, args, grid=grid, block=block)[0], want)

    def test_low_budget_guarded_grid(self):
        from test_codegen_gpu import EXAMPLES, launch, pack

        src = (EXAMPLES / "vadd.ll").read_bytes()
        count, n = 2176, 2051
        a = pack("f", [1.5 * i for i in range(count)])
        b = pack("f", [i - 6 for i in range(count)])
        init = b"\xab" * (4 * count)
        expected = pack("f", [2.5 * i - 6 for i in range(n)]) + init[4*n:]
        for limit, remat, spill in ((8, True, False), (4, False, True), (3, True, True)):
            with self.subTest(limit=limit):
                image = compile_ir(src, max_regs=limit, rematerialize=remat, spill=spill)
                self.assertLessEqual(image.allocation.usage["R"], limit)
                self.assertEqual(bool(image.allocation.spills), spill)
                self.assertEqual(bool(image.allocation.rematerialized), remat)
                actual = launch(image, [init, a, b, n], block=128, grid=17)
                self.assertEqual(actual, [expected, a, b])

    def test_live_ranges_across_loop(self):
        from test_codegen_gpu import EXAMPLES, launch, pack

        values = [0, 1]
        for _ in range(126):
            values.append((values[-2] + values[-1]) & 0xffffffff)
        for remat in (False, True):
            image = compile_ir((EXAMPLES / "loop.ll").read_bytes(), max_regs=3,
                               rematerialize=remat, spill=True)
            self.assertTrue(image.allocation.spills)
            self.assertEqual(launch(image, [bytes(512)], block=128)[0], pack("I", values))

    def test_aligned_quadruples(self):
        from test_codegen_gpu import launch

        source = """
        define void @wide(ptr %dst0, ptr %dst1, ptr %src0, ptr %src1) {
          %a = load <4 x i32>, ptr %src0, align 16
          %b = load <4 x i32>, ptr %src1, align 16
          store <4 x i32> %a, ptr %dst0, align 16
          store <4 x i32> %b, ptr %dst1, align 16
          ret void
        }"""
        image = compile_ir(source, max_regs=6, rematerialize=True, spill=True)
        self.assertIn("STL.128", image.sass)
        self.assertIn("LDL.128", image.sass)
        self.assertEqual(image.allocation.frame_size, 32)
        a, b = bytes(range(16)), bytes(range(32, 48))
        self.assertEqual(launch(image, [bytes(16), bytes(16), a, b]), [a, b, a, b])
