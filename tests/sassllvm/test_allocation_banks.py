"""Physical read accounting and constrained bank-aware recoloring."""

import unittest
from unittest.mock import patch

from assembler import import_sass
from sassllvm.allocation import allocate
from sassllvm.allocation_balance import _Demand
from sassllvm.allocation_banks import evaluate_banks
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel
from sassllvm.render import render


def three(*ops):
    inputs = tuple(Inst("def" + v, "MOV32I $0,1", (v,)) for v in "abc")
    return Kernel("k", (), {v: Reg() for v in "abc"},
                  (Block("entry", inputs + ops + (Inst("end", "EXIT", effect="branch"),)),))


def mov(v, suffix=""):
    return Inst("read" + v + suffix, "MOV RZ,$0", uses=(v,))


def physical(allocation, reuse=True):
    source, _ = render(allocation.kernel, allocation.bindings)
    machine = import_sass(source).schedule(reuse=reuse)
    machine.verify_schedule()
    return machine


class BankTests(unittest.TestCase):
    def test_distinct_rows_and_files(self):
        f = import_sass("""
            FFMA RZ,R2,R4,R6;
            FFMA RZ,R1,R2,R4;
            FADD RZ,R1,R1;
            @P2 IMAD.WIDE.U32 {R0,R1},RZ,R3,{R4,R5};
            STG.E.128 desc[{UR6,UR7}][{R4,R5}],{R8,R9,R10,R11};
            EXIT;
        """)
        report = evaluate_banks(f)
        self.assertEqual([i.cycles for i in report.instructions], [3, 2, 1, 2, 3, 0])
        self.assertEqual((report.peak, report.cycles, report.conflicts), (3, 11, 6))
        self.assertEqual(report.hot_cycles, report.cycles)
        st = report.instructions[4]
        self.assertEqual(st.even, (4, 8, 10))
        self.assertEqual(st.odd, (5, 9, 11))
        self.assertEqual(st.uniform_rows, (1,))

    def test_repeated_register_needs_all_its_slots_reused(self):
        for mask, expected, hot in ((0, (), 2), (1, (), 2), (2, (), 2),
                                    (3, (24,), 1), (4, (26,), 1), (7, (24, 26), 0)):
            machine = import_sass(
                "FFMA R4,R24,R24,R26;[7:7:{}:1:0:%d] FFMA R5,R24,R24,R26;" % mask)
            before, after = evaluate_banks(machine).instructions
            self.assertEqual(before.reused, ())
            self.assertEqual(after.reused, expected)
            self.assertEqual(after.hot_cycles, hot)

    def test_unproven_observed_mark_has_no_credit(self):
        f = import_sass("FFMA R4,R4,R5,R6;[7:7:{}:1:0:1] FFMA R7,R4,R5,R6;")
        self.assertEqual(evaluate_banks(f).instructions[1].reused, ())

    def test_final_bank_report_reflects_issue_boundaries_without_padding(self):
        kernel = three(mov("a"), Inst("write", "MOV32I $0,42", ("b",)),
                       mov("b"), mov("a", "2"))
        image = compile_kernel(kernel, pins={"a": 0, "b": 1, "c": 2})
        self.assertFalse(image.padding)
        self.assertEqual(image.allocation.banks, evaluate_banks(image.machine))

    def test_share_reuse_plan_with_scheduled_and_original_views(self):
        m = import_sass("FFMA R4,R24,R24,R26;[7:7:{}:1:0:1] FFMA R5,R24,R24,R26;")
        plan = m.plan_reuse()
        self.assertTrue(plan.added)
        self.assertEqual(evaluate_banks(m, reuse_plan=plan), evaluate_banks(m))
        self.assertEqual(evaluate_banks(plan.function, reuse_plan=plan), evaluate_banks(plan.function))
        observed = plan.function.plan_reuse(add=False)
        self.assertEqual(evaluate_banks(plan.function, reuse_plan=observed),
                         evaluate_banks(plan.function))

    def test_free_and_full_window(self):
        kernel = three(Inst("add", "FADD RZ,$0,$1", uses=("a", "c")), mov("b"))
        baseline = allocate(kernel, bank_aware=False)
        self.assertEqual(baseline.bindings, {"a": 0, "b": 1, "c": 2})
        for limit in (3, 4, 254):
            with self.subTest(max_regs=limit):
                # R1 is occupied by b. With just three registers the pass
                # must exchange colors on the interference graph.
                a = allocate(kernel, max_regs=limit, reuse=False)
                self.assertEqual(len(set(a.bindings.values())), 3)
                self.assertEqual(a.initial_banks.conflicts, 1)
                self.assertEqual(a.banks.conflicts, 0)
                self.assertEqual(a.banks, evaluate_banks(physical(a, reuse=False)))
                self.assertLessEqual(a.usage["R"], min(6, limit))

    def test_long_component_is_scored_once_per_coloring(self):
        # One live-in spans the entire stream. Reaching the same
        # two-color component from every short range used to cost O(n²).
        regs = {"a": Reg()}
        ops = [Inst("a", "MOV32I $0,1", ("a",))]
        for i in range(256):
            v = f"b{i}"
            regs[v] = Reg()
            ops.extend([Inst(v, "MOV32I $0,2", (v,)),
                        Inst(f"add{i}", "FADD RZ,$0,$1", uses=("a", v))])
        ops.append(Inst("end", "EXIT", effect="branch"))
        k = Kernel("k", (), regs, (Block("entry", tuple(ops)),))
        calls = []
        score = _Demand.delta

        def counted(model, colors, flips):
            calls.append(len(flips))
            return score(model, colors, flips)

        with patch.object(_Demand, "delta", counted):
            a = allocate(k, max_regs=2, reuse=False)
        self.assertEqual(a.banks.conflicts, 0)
        self.assertLessEqual(sum(calls), len(regs))

    def test_exchange_reconsidered_after_a_color_change(self):
        # Every pair is an edge between simultaneously live ranges.
        # A previously rejected exchange becomes beneficial after a swap.
        regs = {v: Reg() for v in "abcdef"}
        pairs = "bd fb af ef ef fc af ed ac fb fb".split()
        ops = [Inst(v, "MOV32I $0,1", (v,)) for v in regs]
        ops.extend(Inst(f"add{i}", "FADD RZ,$0,$1", uses=tuple(pair))
                   for i, pair in enumerate(pairs))
        ops.append(Inst("end", "EXIT", effect="branch"))
        k = Kernel("k", (), regs, (Block("entry", tuple(ops)),))
        a = allocate(k, max_regs=6, reuse=False)
        self.assertEqual((a.initial_banks.conflicts, a.banks.conflicts), (5, 1))

    def test_pins_and_reserved_words_prevent_recoloring(self):
        kernel = three(Inst("add", "FADD RZ,$0,$1", uses=("a", "c")), mov("b"))
        a = allocate(kernel, max_regs=6, pins={"b": 1}, reserved={"R": (3, 5)})
        self.assertEqual(a.bindings, {"a": 0, "b": 1, "c": 2})
        self.assertEqual(a.banks, a.initial_banks)

    def test_high_word_of_live_tuple_blocks_a_bank_exchange(self):
        regs = {"a": Reg(), "b": Reg(), "pair": Reg("R", 2)}
        ops = (Inst("pair", "MOV32I ${0:0},1; MOV32I ${0:1},2", ("pair",)),
               Inst("a", "MOV32I $0,3", ("a",)),
               Inst("b", "MOV32I $0,4", ("b",)),
               Inst("add", "FADD RZ,$0,$1", uses=("a", "b")),
               Inst("hold", "MOV RZ,${0:1}", uses=("pair",)),
               Inst("end", "EXIT", effect="branch"))
        k = Kernel("k", (), regs, (Block("entry", ops),))
        opts = dict(pins={"a": 0}, reserved={"R": (1,)}, reuse=False)
        tight = allocate(k, max_regs=5, **opts)
        self.assertEqual(tight.bindings, {"a": 0, "b": 4, "pair": 2})
        self.assertEqual(tight.banks.conflicts, 1)
        free = allocate(k, max_regs=6, **opts)
        self.assertEqual(free.bindings["b"], 5)
        self.assertEqual(free.banks.conflicts, 0)

    def test_incidental_lane_identity_does_not_block_other_moves(self):
        # x crosses a block boundary, so it cannot alias the tuple
        # globally. It happens to get the right word to elide its MOV.
        # Moving x to an odd word would bring the MOV back. Moving z
        # instead improves the second FADD without changing the first.
        regs = {"pair": Reg("R", 2), "x": Reg(), "y": Reg(), "z": Reg()}
        entry = (Inst("seed", "MOV32I ${0:0},1; MOV32I ${0:1},2", ("pair",)),
                 Inst("extract", "MOV $0,${1:0}", ("x",), ("pair",),
                      word_copies=((0, 0, 0, 0),)),
                 Inst("y", "MOV32I $0,3", ("y",)))
        tail = (Inst("first", "FADD RZ,$0,$1", uses=("x", "y")),
                Inst("z", "MOV32I $0,4", ("z",)),
                Inst("second", "FADD RZ,$0,$1", uses=("z", "y")),
                Inst("end", "EXIT", effect="branch"))
        k = Kernel("k", (), regs, (Block("entry", entry, ("tail",)), Block("tail", tail)))
        image = compile_kernel(k, pins={"pair": 0, "y": 2}, reuse=False)
        a = image.allocation
        self.assertFalse(a.word_aliases)
        self.assertEqual(a.coalesced_words, {"extract": (0,)})
        self.assertNotIn("extract", image.ids)
        self.assertEqual((a.initial_banks.conflicts, a.banks.conflicts), (2, 1))
        self.assertEqual((a.bindings["x"], a.bindings["z"]), (0, 1))

    def test_hot_objective_balances_remaining_slots(self):
        kernel = three(mov("b"), Inst("muladd", "FFMA RZ,$0,$1,$2", uses=("a", "b", "c")))
        a = allocate(kernel, max_regs=3)
        self.assertEqual(a.initial_banks.cycles, a.banks.cycles)
        self.assertEqual(a.initial_banks.hot_cycles - a.banks.hot_cycles, 1)
        self.assertEqual(a.banks, evaluate_banks(physical(a)))

    def test_reuse_can_survive_intervening_read_of_opposite_bank(self):
        kernel = three(mov("a"), mov("c"), mov("a", "2"), mov("b"))
        disabled = allocate(kernel, reuse=False)
        self.assertEqual(disabled.banks, disabled.initial_banks)
        a = allocate(kernel)
        self.assertEqual(a.initial_banks.hot_cycles, 4)
        self.assertEqual(a.banks.hot_cycles, 3)
        self.assertEqual(a.banks.instructions[5].reused, (a.bindings["a"],))
        self.assertEqual(a.banks, evaluate_banks(physical(a)))

    def test_required_reuse_survives_conflicting_read_preference(self):
        kernel = three(mov("a"), mov("b"), mov("a", "2"),
                       Inst("sum", "FADD RZ,$0,$1", uses=("a", "c")))
        # FADD prefers an odd a. The required Rb reuse on the first MOV
        # needs even a to survive the intervening odd read of b.
        pins = {"b": 1, "c": 2}
        required = {("reada", 0): ("Rb",)}
        self.assertEqual(allocate(kernel, pins=pins).bindings["a"] % 2, 1)
        for reuse in (False, True, "balanced"):
            a = allocate(kernel, pins=pins, reuse=reuse, required_reuse=required)
            self.assertEqual(a.bindings["a"] % 2, 0)
            self.assertEqual(a.banks.instructions[5].reused, (a.bindings["a"],))

    def test_mandatory_only_reuse_can_be_enabled_by_recoloring(self):
        kernel = three(mov("a"), mov("c"), mov("a", "2"), mov("b"))
        a = allocate(kernel, reuse=False, required_reuse={("reada", 0): ("Rb",)})
        self.assertNotEqual(a.bindings["a"] % 2, a.bindings["c"] % 2)
        self.assertEqual(a.banks.instructions[5].reused, (a.bindings["a"],))
