"""CPU tests for Machine IR operand-reuse planning."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import assemble_flat, import_sass  # noqa: E402
from assembler.reuse_planner import ReuseConstraintError  # noqa: E402


class MachineReuseTest(unittest.TestCase):
    def test_store_cannot_consume_mov_reuse(self):
        # Triton FP64 dot, i613..617. The LDS overwrites R18:R19, but a
        # cached MOV source can survive both stores and reach the last MOV.
        f = import_sass("""
          MOV.64 {R12,R13}, {R18,R19};
          STL.64 [R1+0x18], {R18,R19};
          LDS.128 {R16,R17,R18,R19}, [R3+UR4+0x8200];
          STL.64 [R1+0x30], {R16,R17};
          MOV.64 {R36,R37}, {R18,R19};
          EXIT;
        """)
        plan = f.plan_reuse()
        self.assertFalse(plan.added)
        self.assertIn((0, 2, "Rb", "intervening-write"),
                      {(r.producer, r.consumer, r.slot, r.code) for r in plan.rejected})
        with self.assertRaisesRegex(ReuseConstraintError, "i0:Rb.*intervening-write.*i2"):
            f.plan_reuse(required_reuse={0: ["Rb"]})
        scheduled = f.schedule(reuse=True)
        scheduled.verify_schedule()
        self.assertEqual(scheduled.instructions[0].reuse_mask, 0)

    def test_mov_pair_still_allows_reuse(self):
        f = import_sass("MOV.64 {R12,R13}, {R18,R19}; MOV.64 {R36,R37}, {R18,R19};")
        self.assertEqual(f.plan_reuse().function.instructions[0].reuse_slots, ("Rb",))

    def test_reuse_across_mio_tracks_the_actual_consumer(self):
        # Same layout as the failing dot, with the reload moved off R18:R19.
        f = import_sass("""
          MOV.64 {R12,R13}, {R18,R19};
          STL.64 [R1+0x18], {R18,R19};
          LDS.128 {R8,R9,R10,R11}, [R3+UR4+0x8200];
          STL.64 [R1+0x30], {R8,R9};
          MOV.64 {R36,R37}, {R18,R19};
          EXIT;
        """)
        plan = f.plan_reuse()
        self.assertEqual([(m.producer, m.consumer, m.slot) for m in plan.added],
                         [(0, 4, "Rb")])
        self.assertEqual(plan.added[0].registers, (("GPR", 18), ("GPR", 19)))
        scheduled = plan.function.schedule()
        scheduled.verify_schedule()
        self.assertEqual(scheduled.encode()[0][1] >> 58 & 7, 2)

    def test_partial_group_overwrite_or_read_blocks_the_whole_pair(self):
        for middle, reason in [
            ("LDS R18, [R2];", "intervening-write"),
            ("LDS R19, [R2];", "intervening-write"),
            ("IADD3 R19, R8, RZ, RZ;", "intervening-write"),
            ("MOV R22, R18;", "consumer-mismatch"),
            ("MOV R22, R19;", "consumer-mismatch"),
            ("MOV R22, R4;", "consumer-mismatch"),
            ("MOV R22, R5;", "consumer-mismatch"),
        ]:
            with self.subTest(middle=middle):
                f = import_sass("MOV.64 {R12,R13}, {R18,R19}; " + middle +
                                " MOV.64 {R36,R37}, {R18,R19};")
                plan = f.plan_reuse()
                self.assertFalse(plan.added)
                self.assertEqual((plan.rejected[0].code, plan.rejected[0].consumer),
                                 (reason, 1))

    def test_scalar_slot_and_parity_conflicts(self):
        def op(rd, slot, reg):
            args = ["RZ"] * 3
            args[slot] = f"R{reg}"
            return f"IADD3 R{rd}, " + ", ".join(args) + ";"

        for slot in range(3):
            for other in range(3):
                for src in (18, 19):
                    for reg in (4, 5):
                        with self.subTest(slot=slot, other=other, src=src, reg=reg):
                            f = import_sass(op(12, slot, src) + op(22, other, reg) +
                                            op(36, slot, src))
                            conflict = slot == other and src % 2 == reg % 2
                            self.assertEqual(f.plan_reuse().function.instructions[0].reuse_mask,
                                             0 if conflict else 1 << slot)

    def test_no_crossing_control_or_unknown_footprints(self):
        for middle, reason in [
            ("@P0 NOP;", "guarded"),
            ("MOV R4, R[UR2];", "unknown-registers"),
            ("#def_label(next)", "cross-block"),
            ("BRA #label(next);\n#def_label(next)", "control-flow"),
        ]:
            with self.subTest(middle=middle):
                f = import_sass("MOV R12, R18;\n" + middle + "\nMOV R36, R18;")
                self.assertFalse(f.plan_reuse().added)
                with self.assertRaisesRegex(ReuseConstraintError, reason):
                    f.plan_reuse(required_reuse={0: ["b"]})

    def test_independent_collector_reads_do_not_consume_but_writes_still_count(self):
        for middle in ("FLO.U32 R8, R18;", "FLO.U32 R8, R4;", "BAR.SYNC 0;"):
            with self.subTest(middle=middle):
                f = import_sass(f"MOV R12, R18; {middle} MOV R36, R18;")
                mark, = f.plan_reuse().added
                self.assertEqual((mark.producer, mark.consumer, mark.slot), (0, 2, "Rb"))
        f = import_sass("MOV R12, R18; FLO.U32 R18, R4; MOV R36, R18;")
        with self.assertRaisesRegex(ReuseConstraintError, "intervening-write.*i1"):
            f.plan_reuse(required_reuse={0: ["b"]})

    def test_coupled_math_without_gpr_reads_leaves_slots_alone(self):
        f = import_sass("MOV R12, R18; UMOV UR4, UR5; MOV R36, R18;")
        mark, = f.plan_reuse().added
        self.assertEqual((mark.producer, mark.consumer, mark.slot), (0, 2, "Rb"))

    def test_coupled_math_reads_even_without_a_matching_opex_bit(self):
        # The SHR form reads Ra but can only encode reuse_src_c.
        for reg, expected in [(18, 1), (4, None), (5, 2)]:
            with self.subTest(reg=reg):
                f = import_sass(f"""
                  IADD3 R12, R18, RZ, RZ;
                  SHR R8, R{reg}, 0x4;
                  IADD3 R36, R18, RZ, RZ;
                """)
                self.assertEqual(f.instructions[1].opex_reuse_slots, (("Rc", 4),))
                marks = f.plan_reuse().added
                self.assertEqual([(m.producer, m.consumer, m.slot) for m in marks],
                                 [] if expected is None else [(0, expected, "Ra")])

    def test_chained_reuse_stops_at_load(self):
        f = import_sass("""
          MOV R12, R18; NOP; MOV R14, R18; MUFU.RCP R22, R18;
          MOV R16, R18; LDS R18, [R2]; MOV R36, R18;
        """)
        plan = f.plan_reuse()
        self.assertEqual([(m.producer, m.consumer) for m in plan.added], [(0, 2), (2, 4)])
        self.assertIn((4, "intervening-write"), {(r.producer, r.code) for r in plan.rejected})

    def test_reuse_must_leave_room_for_adjacent_predicate_raw(self):
        # Triton scan2d cummax. Only the matching PR mask needs the long gap.
        for mask in (0x20, 0x40):
            f = import_sass(f"""
              LOP3.LUT P5, RZ, R55, 0x20, RZ, 0xc0, !PT;
              P2R R75, PR, RZ, {mask:#x};
              LOP3.LUT P5, RZ, R55, 0x40, RZ, 0xc0, !PT;
            """)
            scheduled = f.schedule(reuse=True)
            scheduled.verify_schedule()
            producer = scheduled.instructions[0]
            if mask == 0x20:
                self.assertEqual(producer.reuse_mask, 0)
                self.assertGreaterEqual(producer.controls["stall"], 13)
                with self.assertRaisesRegex(ReuseConstraintError, "stall-range.*13-cycle"):
                    f.plan_reuse(required_reuse={0: ["Ra"]})
            else:
                self.assertEqual(producer.reuse_slots, ("Ra",))

    def test_required_only_remains_required_only_after_schedule(self):
        f = import_sass("IADD3 R8, R2, R3, R4; NOP; IADD3 R9, R2, R3, R4;")
        plan = f.plan_reuse(required_reuse={0: ["b"]}, add=False)
        self.assertEqual(plan.required, plan.added)
        self.assertEqual(plan.required[0].consumer, 2)
        self.assertEqual(plan.function.schedule().instructions[0].reuse_mask, 2)
        self.assertEqual(plan.function.schedule(reuse=True).instructions[0].reuse_mask, 7)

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
        self.assertEqual({r.code for r in plan.rejected if r.producer == 0}, {"end-group"})

        intervening = """
          FFMA R10, R4, R5, R6;[7:7:{}:1:1]
          NOP;[7:7:{}:1:1]
          FFMA R11, R4, R5, R6;[7:7:{}:1:1]
          EXIT;[7:7:{}:5:0]
        """
        plan = import_sass(intervening, controls="observed").plan_reuse()
        self.assertFalse(plan.added)
        self.assertIn("end-group", {r.code for r in plan.rejected})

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
        self.assertIsNone(plan.preserved[0].consumer)
        self.assertEqual(plan.function.encode(), assemble_flat(source))
        plan.function.verify_schedule()

    def test_native_reuse_and_required_reuse_across_load(self):
        for dst in (8, 18):
            with self.subTest(dst=dst):
                f = import_sass(f"""
                  MOV R12, R18;[7:7:{{}}:1:0:2]
                  LDS R{dst}, [R2];[4:7:{{}}:2:0]
                  MOV R36, R18;[7:7:{{4}}:1:0]
                """, controls="observed")
                mark, = f.plan_reuse(add=False).preserved
                self.assertEqual(mark.consumer, 2 if dst == 8 else None)
                if dst == 8:
                    self.assertEqual(f.plan_reuse(required_reuse={0: ["b"]}).required, (mark,))
                else:
                    with self.assertRaisesRegex(ReuseConstraintError, "intervening-write"):
                        f.plan_reuse(required_reuse={0: ["b"]})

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
