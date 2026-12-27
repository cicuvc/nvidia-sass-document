"""Exercise pressure-driven live-range splitting and generated spill code."""

import os
import random
import unittest
from dataclasses import replace
from functools import reduce
from itertools import product
from operator import xor
from unittest.mock import patch

from sassllvm.allocation import AllocationError, RegisterPressureError, allocate
from sassllvm.allocation_analysis import analyze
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


def slot_pair(late):
    """Force spills on either side of an early-clobber permutation."""
    pair = Reg("R", 2)
    regs = {"x": pair, "y": pair, "fill": Reg("R", 4), "desc": Reg("UR", 2),
            "out": pair, "tid": Reg(), "addr": pair}
    overwrite = "; ".join(f"MOV32I ${{0:{i}}},0" for i in range(4))
    ops = [
        Inst("x", "S2R ${0:0},SR_TID.X; MOV32I ${0:1},7", ("x",)),
        Inst("first", overwrite, ("fill",)),
        Inst("y", "MOV ${0:0},${1:1}; MOV ${0:1},${1:0}", ("y",), ("x",), early=True),
        Inst("second", overwrite, ("fill",)),
        Inst("desc", "LDCU.64 $0,#spec_const(SLOT_DEFAULT_CDESC)", ("desc",)),
        Inst("out", "LDC.64 $0,#param(out)", ("out",)),
        Inst("tid", "S2R $0,SR_TID.X", ("tid",)),
        Inst("addr", "IMAD.WIDE.U32 $0,$1,0x10,$2", ("addr",), ("tid", "out")),
        Inst("save", "STG.E.64 desc[$0][$1],$2", (), ("desc", "addr", "y"), "store"),
    ]
    if late:
        ops.append(Inst("late", "STG.E.64 desc[$0][$1+0x8],$2", (), ("desc", "addr", "x"), "store"))
    ops.append(Inst("end", "EXIT", effect="branch"))
    return Kernel("pair", (("out", 8),), regs, (Block("b", tuple(ops)),), pins=(("fill", 0),))


class SplitTests(unittest.TestCase):
    def test_predicates_to_gpr_respect_pins_and_reservations(self):
        names = ["p0", "p1", "p2", "p3", "p4"]
        regs = {v: Reg("P") for v in names}
        ops = [Inst(f"def.{v}", "ISETP.EQ.AND $0,PT,RZ,RZ,PT", (v,)) for v in names]
        ops.extend(Inst(f"read.{v}", "SEL RZ,RZ,1,$0", uses=(v,)) for v in names)
        ops.append(Inst("exit", "EXIT", effect="branch"))
        kernel = Kernel("pred", (), regs, (Block("entry", tuple(ops)),))
        options = dict(reserved={"P": (0, 2, 4, 6)}, pins={"p0": 5})
        for spill in (False, True):
            with self.assertRaisesRegex(RegisterPressureError, "P pressure"):
                compile_kernel(kernel, spill_predicates=False, spill=spill, **options)
        with self.assertRaisesRegex(RegisterPressureError, "R pressure"):
            compile_kernel(kernel, max_regs=1, **options)
        image = compile_kernel(kernel, **options)
        self.assertNotIn("FRAME_SIZE", image.sass)
        self.assertNotIn("STL ", image.sass)
        self.assertNotIn("LDL ", image.sass)
        self.assertEqual(image.cubin, compile_kernel(kernel, spill=True, **options).cubin)
        a = image.allocation
        self.assertEqual(a.bindings["p0"], 5)
        self.assertNotIn("p0", a.predicate_spills)
        self.assertEqual(len(a.predicate_spills), 2)
        self.assertEqual(a.pressure["P"], 3)
        self.assertEqual(a.frame_size, 0)
        for p, v in a.predicate_spills.items():
            self.assertNotIn(p, a.bindings)
            self.assertEqual(a.kernel.regs[v], Reg("R"))
            self.assertEqual(sum(v in i.defs for i in a.kernel.instructions), 1)
            self.assertEqual(sum(v in i.uses for i in a.kernel.instructions), 1)
        for v, reg in a.kernel.regs.items():
            if reg.file == "P":
                self.assertIn(a.bindings[v], (1, 3, 5))
        # The option does not modify a layout that already fits.
        direct = compile_kernel(kernel)
        self.assertIs(direct.allocation.kernel, kernel)
        self.assertEqual(direct.cubin, compile_kernel(kernel, spill_predicates=False).cubin)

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
        with self.assertRaisesRegex(RegisterPressureError, "pair.*2 simultaneous R words"):
            allocate(kernel, max_regs=1, rematerialize=True, spill=True)

    def test_undisturbed_clone_shared_between_users_and_operands(self):
        kernel = pressure()
        image = compile_kernel(kernel, max_regs=2, rematerialize=True, spill=True)
        a = image.allocation
        self.assertEqual(a.rematerialized, ("x",))
        self.assertEqual(a.frame_size, 0)
        self.assertEqual(a.spills, {})
        self.assertNotIn("FRAME_SIZE", image.sass)
        self.assertEqual(a.pressure["R"], 2)
        self.assertEqual(image.ids.count("first"), 1)
        self.assertEqual(image.sass.count(",5;"), 1)
        use = next(i for i in a.kernel.instructions if i.id == "twice")
        again = next(i for i in a.kernel.instructions if i.id == "again")
        self.assertEqual(use.uses[0], use.uses[1])
        self.assertEqual(use.uses[0], again.uses[0])
        self.assertEqual(kernel, pressure())

    def test_overwriting_high_word_requires_a_fresh_pair(self):
        regs = {"pair": Reg("R", 2), "tmp": Reg()}
        ops = [
            Inst("pair", "MOV32I ${0:0},1; MOV32I ${0:1},2", ("pair",), remat=True),
            Inst("clobber", "MOV32I $0,8", ("tmp",)),
            Inst("left", "MOV RZ,${0:1}", uses=("pair",)),
            Inst("second", "MOV32I $0,9", ("tmp",)),
            Inst("right", "MOV RZ,${0:1}", uses=("pair",)),
            Inst("exit", "EXIT", effect="branch"),
        ]
        kernel = Kernel("pair", (), regs, (Block("entry", tuple(ops)),))
        for remat in (True, False):
            image = compile_kernel(kernel, pins={"tmp": 1}, max_regs=2,
                                   rematerialize=remat, spill=True)
            instruction = "MOV32I R1,2;" if remat else "LDL.64"
            self.assertEqual(image.sass.count(instruction), 2)

    def test_reuse_previous_color_unless_consumer_clobbers_it(self):
        for remat, clobber in product((False, True), repeat=2):
            with self.subTest(remat=remat, clobber=clobber):
                kernel = pressure()
                ops = list(kernel.instructions)
                # The first reload needs R1 while R0 holds a. The second
                # prefers the now-free R0 but can still read the copy in R1.
                ops[4] = replace(ops[4], uses=("x", "a"))
                if clobber:
                    ops[5] = Inst("again", "MOV32I $0,0; IADD $0,PT,$0,$1",
                                  ("b",), ("x",), early=True)
                kernel = replace(kernel, blocks=(Block("entry", tuple(ops)),))
                image = compile_kernel(kernel, pins={"a": 0, "b": 1}, max_regs=2,
                                       bank_aware=False, rematerialize=remat, spill=True)
                self.assertEqual(image.sass.count(",5;" if remat else "LDL "), 1 + clobber)
                a = image.allocation
                first, last = (i.uses[0] for i in a.kernel.instructions if i.id in ("twice", "again"))
                self.assertEqual(a.bindings[first], 1)
                self.assertEqual(a.bindings[last], 0 if clobber else 1)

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
        self.assertEqual(insts[n + 1].id, "twice")
        self.assertEqual(insts[n].uses[1], insts[n].defs[0])
        self.assertIn("#pragma FRAME_SIZE(8)", image.sass)
        # Both following reads reuse the updated value in place. No local
        # load can observe a second store after the update.
        self.assertEqual(image.sass.count("STL ["), 1)
        self.assertEqual(image.sass.count("LDL "), 1)

    def test_keep_updated_slot_if_a_later_reload_needs_it(self):
        kernel = pressure(partial=True, extra=(
            Inst("overwrite0", "MOV32I $0,1", ("a",)),
            Inst("overwrite1", "MOV32I $0,2", ("b",)),
            Inst("late", "MOV RZ,$0", uses=("x",)),
        ))
        image = compile_kernel(kernel, pins={"a": 0, "b": 1}, max_regs=2, spill=True)
        self.assertEqual(image.sass.count("STL ["), 2)
        self.assertEqual(image.sass.count("LDL "), 2)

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
        with patch("sassllvm.allocation.analyze", wraps=analyze) as analysis:
            a = allocate(kernel, max_regs=2, pins=pins, spill=True)
            self.assertEqual(analysis.call_count, 2)  # one batched rewrite
        self.assertEqual(a.spills, {"x0": -4, "x1": -4, "x2": -4})
        self.assertEqual(a.frame_size, 8)

    def test_slot_lifetime_ends_at_last_physical_reload(self):
        for late in (False, True):
            a = allocate(slot_pair(late), max_regs=4, spill=True)
            # The permutation requires distinct physical input and output
            # pairs. Their memory copies overlap only when x is read again.
            self.assertEqual(a.spills["x"] == a.spills["y"], not late)
            self.assertEqual(a.frame_size, 16 if late else 8)

    def test_pack_wide_slots_first_to_avoid_alignment_holes(self):
        regs = {"x": Reg(), "q": Reg("R", 4), "fill": Reg("R", 4)}
        quad = "; ".join(f"MOV32I ${{0:{i}}},{i + 1}" for i in range(4))
        ops = (
            Inst("x", "MOV32I $0,1", ("x",)),
            Inst("q", quad, ("q",)),
            Inst("overwrite", quad, ("fill",)),
            Inst("read", "MOV RZ,$0", uses=("x",)),
            *(Inst(f"use{i}", f"MOV RZ,${{0:{i % 4}}}", uses=("q",)) for i in range(6)),
            Inst("exit", "EXIT", effect="branch"),
        )
        kernel = Kernel("wide", (), regs, (Block("b", ops),))
        a = allocate(kernel, max_regs=4, pins={"fill": 0}, spill=True)
        self.assertEqual(a.spills, {"q": -16, "x": -20})
        self.assertEqual(a.frame_size, 24)


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sass-llc and sm_120")
class SplitGPU(unittest.TestCase):
    def test_last_reload_then_overwrite_same_slot(self):
        from test_codegen_gpu import launch, pack

        for late, mode in product((False, True), ("default", "tuned")):
            image = compile_kernel(slot_pair(late), max_regs=4, spill=True, schedule_mode=mode)
            expected = pack("I", [v for t in range(128)
                                  for v in (7, t, t if late else 0, 7 if late else 0)])
            self.assertEqual(launch(image, [bytes(len(expected))], block=128), [expected])

    def test_tensor_frame_after_redundant_stores_removed(self):
        from test_codegen_gpu import launch
        from test_tensor import native, tile

        for fmt in ("bf16", "s8"):
            a, b, c, d = tile(fmt, 137)
            image = compile_ir(native(fmt), max_regs=10, spill=True)
            # The long-lived address pair still needs a slot. An accumulator
            # that reaches its use in place must not occupy another 16 bytes.
            self.assertLessEqual(image.allocation.frame_size, 8)
            self.assertNotIn("STL.128", image.sass)
            self.assertEqual(launch(image, [bytes(len(d)), a, b, c], block=32), [d, a, b, c])

    @unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "large generated frame")
    def test_generated_frame_over_one_kib(self):
        from test_codegen_gpu import TID, launch, pack

        # Keep 150 i64 results live over the midpoint, then reload them in
        # a shuffled order. This exercises carry temporaries, pair alignment,
        # pressure batching and an ABI frame larger than the small launch area.
        rng = random.Random(42)
        values = [rng.getrandbits(63) for _ in range(150)]
        body = [TID, "define void @wide_frame(ptr %out) {",
                "%t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()",
                "%wide = zext i32 %t to i64",
                "%dst = getelementptr i64, ptr %out, i64 %wide"]
        body.extend(f"%v{i} = add i64 %wide, {n}" for i, n in enumerate(values))
        order = list(range(len(values)))
        rng.shuffle(order)
        prev = f"%v{order[0]}"
        for i in order[1:]:
            body.append(f"%r{i} = xor i64 {prev}, %v{i}")
            prev = f"%r{i}"
        body.extend([f"store i64 {prev}, ptr %dst", "ret void", "}"])
        selected = select_ir("\n".join(body))
        image = compile_kernel(selected, max_regs=12, rematerialize=True, spill=True)
        self.assertGreater(image.allocation.frame_size, 1024)
        self.assertLessEqual(image.allocation.usage["R"], 12)
        expected = pack("Q", [reduce(xor, (t + n for n in values)) for t in range(128)])
        for _ in range(3):
            self.assertEqual(launch(image, [bytes(1024)], block=128)[0], expected)

    def test_predicate_spill_and_local_carriers(self):
        from test_codegen_gpu import TID, launch, pack

        # Keep twelve distinct predicates live. Each condition is true on
        # exactly one lane in the block, and forwards a different bit.
        body = [TID, "define void @preds(ptr %out) {",
                "%t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()",
                "%wide = zext i32 %t to i64",
                "%dst = getelementptr i32, ptr %out, i64 %wide"]
        body.extend(f"%p{i} = icmp eq i32 %t, {7*i}" for i in range(12))
        prev = "0"
        for i in range(12):
            body.append(f"%r{i} = select i1 %p{i}, i32 {1 << i}, i32 {prev}")
            prev = f"%r{i}"
        body.extend([f"store i32 {prev}, ptr %dst", "ret void", "}"])
        selected = select_ir("\n".join(body))
        expected = pack("I", [1 << (t // 7) if t % 7 == 0 and t < 84 else 0 for t in range(128)])
        for mode, budget in product(("default", "tuned"), (254, 3)):
            with self.subTest(mode=mode, budget=budget):
                image = compile_kernel(selected, schedule_mode=mode, max_regs=budget,
                                       rematerialize=True, spill=budget == 3)
                a = image.allocation
                self.assertGreaterEqual(len(a.predicate_spills), 5)
                self.assertLessEqual(a.pressure["P"], 7)
                if budget == 3:
                    self.assertTrue(a.spills.keys() & set(a.predicate_spills.values()))
                else:
                    self.assertEqual(a.frame_size, 0)
                self.assertEqual(launch(image, [bytes(512)], block=128)[0], expected)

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
