"""CPU tests for Machine IR operand-reuse planning."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import assemble_flat, import_sass  # noqa: E402
from assembler.reuse_planner import ReuseConstraintError  # noqa: E402


class MachineReuseTest(unittest.TestCase):
    def test_safe_scalar_pair_is_added_and_survives_scheduling(self):
        source = """
          FFMA R20, R4, R5, R6;
          FFMA R21, R4, R7, R8;
          EXIT;
        """
        f = import_sass(source, controls="observed")
        plan = f.plan_reuse()
        self.assertEqual([(m.producer, m.consumer, m.slot) for m in plan.added],
                         [(0, 1, "Ra")])
        self.assertEqual(plan.function.instructions[0].reuse_slots, ("Ra",))
        self.assertEqual(plan.function.instructions[0].planned_reuse, 1)
        self.assertEqual(plan.function.instructions[0].controls["yield_val"], 0)
        self.assertIn("reuse=[Ra]", plan.function.to_mir(ssa=False))

        scheduled = plan.function.schedule()
        scheduled.verify_schedule()
        self.assertEqual(scheduled.instructions[0].reuse_slots, ("Ra",))
        self.assertTrue(scheduled.encode())

    def test_producer_self_write_is_rejected(self):
        source = """
          FFMA R10, R10, R5, R6;[7:7:{}:1:1]
          FFMA R11, R10, R7, R8;[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(source, controls="observed").plan_reuse()
        self.assertFalse(plan.added)
        self.assertIn("source-overwritten",
                      {r.code for r in plan.rejected if r.slot == "Ra"})

    def test_c_slot_uses_opex_bit_two(self):
        source = """
          FFMA R20, R4, R5, R6;
          FFMA R21, R7, R8, R6;
          EXIT;
        """
        plan = import_sass(source).plan_reuse()
        self.assertEqual([(m.producer, m.consumer, m.slot) for m in plan.added],
                         [(0, 1, "Rc")])
        self.assertEqual(plan.function.instructions[0].reuse_mask, 4)
        self.assertEqual(plan.function.instructions[0].planned_reuse, 4)

    def test_all_three_slots_share_one_mask(self):
        source = """
          FFMA R20, R4, R5, R6;
          FFMA R21, R4, R5, R6;
          EXIT;
        """
        plan = import_sass(source).plan_reuse()
        self.assertEqual([m.slot for m in plan.added], ["Ra", "Rb", "Rc"])
        self.assertEqual(plan.function.instructions[0].reuse_mask, 7)
        self.assertEqual(plan.function.instructions[0].reuse_slots,
                         ("Ra", "Rb", "Rc"))

    def test_consumer_requires_exact_register_and_slot(self):
        same_register_other_slot = """
          FFMA R10, R4, R5, R6;[7:7:{}:1:1]
          FFMA R11, R5, R4, R7;[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(same_register_other_slot, controls="observed").plan_reuse()
        self.assertFalse(plan.added)
        self.assertEqual({r.slot for r in plan.rejected}, {"Ra", "Rb", "Rc"})
        self.assertEqual({r.code for r in plan.rejected}, {"consumer-mismatch"})

        intervening = """
          FFMA R10, R4, R5, R6;[7:7:{}:1:1]
          NOP;[7:7:{}:1:1]
          FFMA R11, R4, R5, R6;[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(intervening, controls="observed").plan_reuse()
        self.assertFalse(plan.added)
        self.assertIn("consumer-mismatch", {r.code for r in plan.rejected})

    def test_guarded_pair_is_not_planned(self):
        source = """
          @P0 FFMA R10, R4, R5, R6;[7:7:{}:1:1]
          @P0 FFMA R11, R4, R7, R8;[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(source, controls="observed").plan_reuse()
        self.assertFalse(plan.added)
        self.assertIn("guarded", {r.code for r in plan.rejected})

    def test_native_reuse_is_preserved_and_verified(self):
        source = """
          FFMA R20, R4, R5, R6;[7:7:{}:8:0:1]
          FFMA R21, R7, R8, R9;[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(source, controls="observed").plan_reuse()
        self.assertEqual(plan.function.instructions[0].reuse_slots, ("Ra",))
        self.assertEqual(plan.function.instructions[0].planned_reuse, 1)
        self.assertEqual([(m.producer, m.slot) for m in plan.preserved], [(0, "Ra")])
        self.assertEqual(plan.function.encode(), assemble_flat(source))
        plan.function.verify_schedule()

    def test_hmma_rb_self_write_is_rejected_and_safe_rb_is_added(self):
        hazard = """
          HMMA.16816.F32.BF16 {R20,R21,R22,R23}, {R16,R17,R18,R19}, {R20,R21}, {R24,R25,R26,R27};[7:7:{}:1:1]
          HMMA.16816.F32.BF16 {R40,R41,R42,R43}, {R32,R33,R34,R35}, {R20,R21}, {R28,R29,R30,R31};[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(hazard, controls="observed").plan_reuse()
        self.assertFalse(plan.added)
        self.assertIn("source-overwritten",
                      {r.code for r in plan.rejected if r.slot == "Rb"})

        safe = """
          HMMA.16816.F32.BF16 {R40,R41,R42,R43}, {R16,R17,R18,R19}, {R20,R21}, {R24,R25,R26,R27};[7:7:{}:1:1]
          HMMA.16816.F32.BF16 {R44,R45,R46,R47}, {R32,R33,R34,R35}, {R20,R21}, {R28,R29,R30,R31};[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(safe, controls="observed").plan_reuse()
        self.assertEqual([(m.producer, m.consumer, m.slot) for m in plan.added],
                         [(0, 1, "Rb")])
        self.assertEqual(plan.function.instructions[0].reuse_slots, ("Rb",))
        self.assertEqual(plan.function.encode()[0], assemble_flat(
            "HMMA.16816.F32.BF16 {R40,R41,R42,R43}, {R16,R17,R18,R19}, "
            "{R20,R21}, {R24,R25,R26,R27};[7:7:{}:1:0:2]")[0])

    def test_observed_yield_allows_reuse(self):
        source = """
          FFMA R20, R4, R5, R6;[7:7:{}:1:1]
          FFMA R21, R4, R7, R8;[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(source).plan_reuse()
        self.assertTrue(plan.added)
        self.assertEqual(plan.function.schedule().instructions[0].controls["yield_val"], 0)

    def test_input_requirement_accepts_label_and_slot_alias(self):
        source = """
          #def_label(producer)
          FFMA R20, R4, R5, R6;
          FFMA R21, R4, R7, R8;
          EXIT;
        """
        f = import_sass(source, required_reuse={"producer": ["reuse_src_a"]})
        self.assertEqual(f.required_reuse, frozenset({(0, "Ra")}))
        self.assertIn("required_reuse [i0:Ra]", f.to_mir(ssa=False))
        plan = f.plan_reuse()
        self.assertEqual([(m.producer, m.consumer, m.slot) for m in plan.required],
                         [(0, 1, "Ra")])
        self.assertEqual([(m.producer, m.consumer, m.slot) for m in plan.added],
                         [(0, 1, "Ra")])

    def test_planner_call_can_add_requirement(self):
        source = """
          FFMA R20, R4, R5, R6;
          FFMA R21, R7, R8, R6;
          EXIT;
        """
        plan = import_sass(source).plan_reuse(required_reuse={0: ["c"]})
        self.assertEqual(plan.function.required_reuse, frozenset({(0, "Rc")}))
        self.assertEqual(plan.function.instructions[0].reuse_mask, 4)

    def test_schedule_honors_input_requirement_and_opt_in_reuse(self):
        required = """
          FFMA R20, R4, R5, R6;
          FFMA R21, R7, R8, R6;
          EXIT;
        """
        scheduled = import_sass(
            required, required_reuse={0: ["Rc"]}).schedule()
        scheduled.verify_schedule()
        self.assertEqual(scheduled.instructions[0].reuse_slots, ("Rc",))

        optional = """
          FFMA R20, R4, R5, R6;
          FFMA R21, R4, R7, R8;
          EXIT;
        """
        scheduled = import_sass(optional).schedule(reuse=True)
        scheduled.verify_schedule()
        self.assertEqual(scheduled.instructions[0].reuse_slots, ("Ra",))

    def test_preserve_only_disables_optional_selection(self):
        source = """
          FFMA R20, R4, R5, R6;
          FFMA R21, R4, R7, R8;
          EXIT;
        """
        plan = import_sass(source).plan_reuse(add=False)
        self.assertFalse(plan.added)
        self.assertIn("disabled", {r.code for r in plan.rejected})
        self.assertFalse(plan.function.instructions[0].reuse_mask)

    def test_unsafe_required_reuse_raises(self):
        source = """
          FFMA R10, R10, R5, R6;
          FFMA R11, R10, R7, R8;
          EXIT;
        """
        f = import_sass(source, required_reuse={0: ["Ra"]})
        with self.assertRaisesRegex(ReuseConstraintError,
                                    r"i0:Ra.*source-overwritten"):
            f.plan_reuse()

    def test_requirement_on_unsupported_operand_raises(self):
        source = """
          HMMA.16816.F32.BF16 {R40,R41,R42,R43}, {R16,R17,R18,R19}, {R20,R21}, {R24,R25,R26,R27};
          HMMA.16816.F32.BF16 {R44,R45,R46,R47}, {R16,R17,R18,R19}, {R20,R21}, {R24,R25,R26,R27};
          EXIT;
        """
        f = import_sass(source, required_reuse={0: ["Ra"]})
        with self.assertRaisesRegex(ReuseConstraintError,
                                    r"i0:Ra.*unsupported-slot"):
            f.plan_reuse()

    def test_bad_requirement_slot_is_rejected_at_import(self):
        with self.assertRaisesRegex(ValueError, "unknown required reuse slot"):
            import_sass("FFMA R20, R4, R5, R6;", required_reuse={0: ["Rd"]})


if __name__ == "__main__":
    unittest.main()
