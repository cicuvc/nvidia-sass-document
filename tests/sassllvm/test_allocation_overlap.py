"""Independent read-bank diagnostic for scheduled FMA-Lite code."""

from dataclasses import replace
import unittest

from assembler import import_sass
from sassllvm.allocation_banks import evaluate_banks
from sassllvm.allocation_overlap import evaluate_read_overlap


def code(*rows):
    text = "\n".join(row if ";" in row else row + ";[7:7:{}:1:0]" for row in rows)
    return import_sass("#fn probe() {\n" + text + "\n}")


def ffma(pattern):
    indices = {"E": iter((0, 4, 6)), "O": iter((3, 5, 7))}
    return "FFMA RZ," + ",".join(f"R{next(indices[b])}" for b in pattern)


class Overlap(unittest.TestCase):
    def test_same_cold_cost_different_overlap(self):
        for pattern, cost in (
            (("EEO",), 384),
            (("EEO", "EOO"), 288),
            (("EEO",) * 4 + ("EOO",) * 4, 337),
            (("EEO", "EOE", "OEE", "EEO", "OOE", "OEO", "EOO", "OOE"), 290),
        ):
            with self.subTest(pattern=pattern):
                m = code(*(ffma(s) for s in pattern * (192 // len(pattern))))
                report = evaluate_read_overlap(m)
                self.assertEqual(report.cycles, cost)
                self.assertEqual(report.cycles_per_op, cost / 192)
                self.assertEqual(report.even + report.odd, 576)
                self.assertEqual(report.floor, 384 if len(pattern) == 1 else 288)
                self.assertEqual(report.serial_cycles, 384)
                self.assertEqual(evaluate_banks(m).cycles, report.serial_cycles)
                self.assertEqual(report.instructions[-1].cycles, cost)

    def test_dense_slice(self):
        m = code("NOP", "FFMA RZ,R0,R4,R3", "FADD R12,R4,R3", "FMUL R15,R1,R2", "EXIT")
        report = evaluate_read_overlap(m, start=1, stop=4)
        self.assertEqual([(s.pc, s.slots) for s in report.instructions],
                         [(1, "EEO"), (2, "E-O"), (3, "OE-")])
        self.assertEqual((report.even, report.odd, report.floor, report.cycles),
                         (4, 3, 4, 4))

    def test_same_role_can_limit_overlap(self):
        for count, cost in ((2, 25), (3, 36)):
            rows = ("FADD RZ,R0,R1",) * count + ("FADD RZ,R0,R2", "FADD RZ,R1,R3")
            report = evaluate_read_overlap(code(*(rows * 6)))
            self.assertEqual(report.cycles, cost)
            self.assertEqual(report.floor, 6 * (count + 2))

    def test_unsupported(self):
        for reason, rows in (
            ("FFMA", ("IADD3 RZ,R1,R2,R3",)),
            ("unconditional", ("@P0 FADD RZ,R1,R2",)),
            ("stall", ("FADD RZ,R1,R2;[7:7:{}:2:0]",)),
            ("scoreboards", ("FFMA RZ,R0,R1,R2;[7:7:{1}:1:0]",)),
            ("distinct", ("FFMA RZ,R0,R1,R0",)),
            ("distinct", ("FADD RZ,R1,RZ",)),
            ("distinct", ("FFMA RZ,R1,R2,UR3",)),
            ("reads a result", ("FADD R6,R0,R1", "FADD RZ,R6,R2")),
            ("separate", ("FADD RZ,R0,R1", "FADD R0,R3,R2")),
            ("within 16", ("FADD R6,R0,R1", "FADD R6,R3,R2")),
        ):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, reason):
                evaluate_read_overlap(code(*rows))

    def test_reuse_in_or_before_slice(self):
        m = code("FFMA RZ,R0,R4,R3;[7:7:{}:1:0:1]", "FFMA RZ,R0,R4,R3")
        with self.assertRaisesRegex(ValueError, "operand reuse"):
            evaluate_read_overlap(m)
        with self.assertRaisesRegex(ValueError, "incoming"):
            evaluate_read_overlap(m, start=1)

    def test_invalid_slice(self):
        m = code("FADD RZ,R0,R1")
        for start, stop in ((-1, 1), (0, 0), (1, 0), (False, 1), (0, 2), (0, 0.5)):
            with self.subTest(bounds=(start, stop)), self.assertRaises(ValueError):
                evaluate_read_overlap(m, start=start, stop=stop)
        with self.assertRaisesRegex(ValueError, "sm120"):
            evaluate_read_overlap(replace(m, target="sm90"))
        split = code("FADD RZ,R0,R1", "#def_label(second)\nFADD RZ,R0,R1")
        with self.assertRaisesRegex(ValueError, "basic block"):
            evaluate_read_overlap(split)
