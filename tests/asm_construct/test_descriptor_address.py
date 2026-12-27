"""A uniform address cannot occupy the same slot as a descriptor."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import assemble_flat, import_sass  # noqa: E402


class DescriptorAddress(unittest.TestCase):
    def test_reject_dropped_uniform_base_or_index(self):
        for address in ("{UR6,UR7}", "{UR6,UR7}+0x10", "{UR8,UR9}-0x10",
                        "{R4,R5}+UR6", "{R4,R5}+UR6-0x10"):
            operand = "desc[{UR2,UR3}][" + address + "]"
            for op in (f"LDG.E R0, {operand}", f"STG.E {operand}, R0"):
                with self.subTest(op=op):
                    with self.assertRaisesRegex(SyntaxError, "descriptor address"):
                        assemble_flat(op + ";[7:7:{}:5:1]")
                    with self.assertRaisesRegex(SyntaxError, "descriptor address"):
                        import_sass(op + ";")

    def test_encodable_forms_retain_their_operands(self):
        for op, gprs, uniforms in (
            ("LDG.E R0, desc[{UR2,UR3}][{R4,R5}+0x10]", (4, 5), (2, 3)),
            ("STG.E desc[{UR2,UR3}][{R4,R5}-0x10], R0", (0, 4, 5), (2, 3)),
            ("LDG.E R0, [{UR2,UR3}+0x10]", (), (2, 3)),
            ("STG.E [{UR2,UR3}-0x10], R0", (0,), (2, 3)),
            ("LDS R2, [R4+UR6+0x10]", (4,), (6,)),
            ("STS [R4+UR6+0x10], R2", (2, 4), (6,)),
        ):
            with self.subTest(op=op):
                reads = import_sass(op + ";").instructions[0].data_reads
                expected = {("GPR", word) for word in gprs} | {("UGPR", word) for word in uniforms}
                self.assertEqual(set(reads), expected)
                self.assertEqual(len(assemble_flat(op + ";[7:7:{}:5:1]")), 1)


if __name__ == "__main__":
    unittest.main()
