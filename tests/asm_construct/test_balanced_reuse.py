"""Optional sm120 reuse decisions at dependent arithmetic chains."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import import_sass


CHAIN = "FFMA R7,R7,R0,0f3f800000; FFMA R7,R7,R0,0f40000000;"


class BalancedTests(unittest.TestCase):
    def test_immediate_addend_chain(self):
        f = import_sass(CHAIN)
        old = f.schedule(reuse=True)
        new = f.schedule(reuse="balanced")
        self.assertEqual(old.instructions[0].reuse_slots, ("Rb",))
        self.assertEqual(new.instructions[0].reuse_slots, ())
        self.assertEqual(new.instructions[0].controls["yield_val"], 1)
        self.assertEqual(new.encode(), f.schedule().encode())
        self.assertEqual(f.schedule(reuse=True).encode(), old.encode())
        rejected = f.plan_reuse(prefer_yield=True).rejected
        self.assertIn((0, "Rb", "prefer-end-group"),
                      [(m.producer, m.slot, m.code) for m in rejected])
        new.verify_schedule()

    def test_three_sources_and_independent_pairs(self):
        for text in ("FFMA R7,R7,R0,R1; FFMA R7,R7,R0,R2;",
                     "FFMA R7,R7,R0,0f3f800000; FFMA R7,R7,R0,R2;",
                     "FFMA R7,R7,R0,0f3f800000; FFMA R8,R8,R0,0f40000000;"):
            with self.subTest(text=text):
                f = import_sass(text)
                g = f.schedule(reuse="balanced")
                self.assertEqual(g.instructions[0].reuse_slots, ("Rb",))
                self.assertEqual(g.encode(), f.schedule(reuse=True).encode())
                g.verify_schedule()

    def test_native_and_required_marks(self):
        required = import_sass(CHAIN, required_reuse={0: "Rb"})
        native = import_sass(CHAIN.replace(";", ";[7:7:{}:4:0:2]", 1))
        for f in (required, native):
            trial = f.schedule(reuse="balanced")
            self.assertEqual(trial.instructions[0].reuse_slots, ("Rb",))
            trial.verify_schedule()

    def test_end_group_prunes_only_expired_slots(self):
        text = ("FFMA R6,R0,R1,R2; FADD R3,R0,0f3f800000; "
                "FFMA R7,R8,R1,R3; EXIT;")
        raw = import_sass(text)
        self.assertEqual(raw.schedule(reuse=True).instructions[0].reuse_slots, ("Ra", "Rb"))
        trial = raw.schedule(reuse="balanced")
        self.assertEqual(trial.instructions[1].controls["yield_val"], 1)
        self.assertEqual(trial.instructions[0].reuse_slots, ("Ra",))
        self.assertEqual(trial.instructions[0].planned_reuse, 1)
        trial.verify_schedule()
        required = import_sass(text, required_reuse={0: "Rb"}).schedule(reuse="balanced")
        self.assertEqual(required.instructions[0].reuse_slots, ("Ra", "Rb"))
        self.assertEqual(required.instructions[1].controls["yield_val"], 0)
        required.verify_schedule()
        native = import_sass(text.replace(";", ";[7:7:{}:1:0:3]", 1))
        self.assertEqual(native.schedule(reuse="balanced").instructions[0].reuse_slots, ("Ra", "Rb"))

    def test_consumer_may_end_group(self):
        f = import_sass("FFMA R6,R0,R1,R2; NOP; FFMA R7,R0,R1,R3; IADD R9,PT,R7,R2; EXIT;")
        trial = f.schedule(reuse="balanced")
        self.assertEqual(trial.instructions[0].reuse_slots, ("Ra", "Rb"))
        self.assertEqual(trial.instructions[1].controls["yield_val"], 0)
        self.assertEqual(trial.instructions[2].controls["yield_val"], 1)
        trial.verify_schedule()

    def test_unknown_policy(self):
        with self.assertRaisesRegex(ValueError, "unknown reuse policy"):
            import_sass(CHAIN).schedule(reuse="optional")


if __name__ == "__main__":
    unittest.main()
