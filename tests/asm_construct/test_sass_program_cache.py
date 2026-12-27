"""Per-parse catalog selection must preserve physical sm120 bindings."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import import_sass
from assembler.catalog_v2 import sm120_backend
from assembler.machine_ir import RelativeTarget
from assembler.sass_matcher import MatchError
from assembler.sass_program import BoundProgram


class ImportMatches(unittest.TestCase):
    def setUp(self):
        self.matcher, self.encoder = sm120_backend()

    def parse(self, source, *, cached=True):
        return BoundProgram.parse(source, self.matcher, unscheduled=True, import_ir=cached)

    def test_controls_locations_and_parse_scope(self):
        src = ("FFMA R8,R0,R1,R2;[7:7:{}:1:0:1]\n\n"
               "FFMA R8,R0,R1,R2;[7:7:{}:2:0:6]\n"
               "FFMA R8,R2,R1,R0;[7:7:{}:1:0:4]")
        with patch.object(self.matcher, "match", wraps=self.matcher.match) as calls:
            a = self.parse(src)
            self.assertEqual(calls.call_count, 2)
            b = self.parse(src)
            self.assertEqual(calls.call_count, 4)
            direct = self.parse(src, cached=False)
            self.assertEqual(calls.call_count, 7)
        self.assertEqual(a.encode(self.encoder), direct.encode(self.encoder))
        self.assertEqual([i.line for i in a.instructions], [1, 3, 4])
        self.assertEqual(len(set(a.sites.values())), 3)
        first, second, _ = a.matches
        for field in ("slot_map", "inputs", "warnings", "op_sizes", "operand_groups"):
            self.assertIsNot(getattr(first, field), getattr(second, field))
        second.slot_map["Rb"] = 17
        self.assertEqual(first.slot_map, b.matches[1].slot_map)
        x, y, z = import_sass(src).instructions
        self.assertEqual((x.reuse_slots, y.reuse_slots, z.reuse_slots),
                         (("Ra",), ("Rb", "Rc"), ("Rc",)))
        self.assertEqual(x.data_reads, y.data_reads)
        self.assertEqual(x.data_reads["GPR", 0], {"Ra"})
        self.assertEqual(z.data_reads["GPR", 0], {"Rc"})

    def test_per_pc_indexed_register_inputs(self):
        src = "MOV R[UR5],R16; MOV R[UR5],R16;"
        inputs = {0: {"dynamic_register_range": {"URd": [40, 43]}},
                  1: {"dynamic_register_range": {"URd": [84, 85]}}}
        a, b = import_sass(src, instruction_inputs=inputs).instructions
        self.assertEqual(set(a.writes), {("GPR", n) for n in range(40, 44)})
        self.assertEqual(set(b.writes), {("GPR", 84), ("GPR", 85)})

    def test_builtin_expansion_and_relative_targets(self):
        src = "#fn k(){\n#!mbarrier_arrive(UR6)\n#!mbarrier_arrive(UR6)\nEXIT;\n}"
        with patch.object(self.matcher, "match", wraps=self.matcher.match) as calls:
            program = self.parse(src)
            self.assertEqual(calls.call_count, 3)
        self.assertEqual(len(program.expansions), 2)
        self.assertEqual(len(program.matches), 5)
        self.assertEqual(program.encode(self.encoder), self.parse(src, cached=False).encode(self.encoder))
        branch = "@P0 BRA #label(one); #def_label(one) @P0 BRA #label(two); #def_label(two) EXIT;"
        a, b, _ = import_sass(branch).instructions
        self.assertEqual(a.slots["sImm"], RelativeTarget(1, "one"))
        self.assertEqual(b.slots["sImm"], RelativeTarget(2, "two"))

    def test_operand_equality_and_diagnostics(self):
        # Signed zero compares equal numerically. Its encoding differs.
        src = ("FADD R4,R2,0f00000000; FADD R4,R2,0f80000000; "
               "FADD R4,R2,R3; FADD R4,-R2,R3; @P1 FADD R4,R2,R3; @!P1 FADD R4,R2,R3;")
        words = self.parse(src).encode(self.encoder)
        self.assertEqual(words, self.parse(src, cached=False).encode(self.encoder))
        self.assertEqual(len(set(words)), 6)
        with self.assertRaisesRegex(MatchError, "inst 2: .*MOV"):
            self.parse("MOV R4,R5; MOV R4,R5; MOV {R4,R5},R5;")
        with self.assertRaisesRegex(MatchError, "inst 1: .*predicate"):
            self.parse("@P0 MOV R4,R5; @UP0 MOV R4,R5;")


if __name__ == "__main__":
    unittest.main()
