"""Validate the exact W5 math forms and the large-grid probe controls."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, import_sass
from experiments.sm120_schedule.check_pairs import (
    MATH, PRIMARY, THREADS, build, core_pairs, image, inputs, math_pairs, run,
)

GPU = '--gpu' in sys.argv
if GPU:
    sys.argv.remove('--gpu')


class MathProfiles(unittest.TestCase):
    def test_adjacent_forms(self):
        tightened = 0
        for pair in math_pairs():
            with self.subTest(name=pair.name):
                f = import_sass(f'{pair.first}; {pair.second};')
                original = f.schedule()
                g = f.schedule(latency_profile=MATH)
                g.verify_schedule(latency_profile=MATH)
                self.assertEqual(g.instructions[0].controls['stall'], pair.gap)
                if original.encode() == g.encode():
                    continue
                tightened += 1
                self.assertEqual(original.instructions[0].controls['stall'], 6)
                self.assertEqual(pair.gap, 5)
                controls = [i.complete_controls() for i in g.instructions]
                controls[0].stall = 4
                with self.assertRaisesRegex(ValueError, 'sm120-fp32-' + pair.name):
                    g._with_controls(controls).verify_schedule(latency_profile=MATH)
        self.assertEqual(tightened, 10)

    def unchanged(self, source):
        f = import_sass(source)
        self.assertEqual(f.schedule().encode(), f.schedule(latency_profile=MATH).encode(), source)

    def test_placement(self):
        for pair in math_pairs():
            with self.subTest(name=pair.name):
                self.unchanged(f'@P4 {pair.first}; {pair.second};')
                self.unchanged(f'{pair.first}; @!P4 {pair.second};')
                self.unchanged(f'{pair.first}; NOP; {pair.second};')
                self.unchanged(f'@P4 BRA #label(next); {pair.first}; '
                               f'#def_label(next) {pair.second}; EXIT;')

    def test_operand_constraints(self):
        for source in (
            'FSETP.LT.AND P1,PT,R8,RZ,PT; SEL R20,R9,0x1,!P1;',
            'FSETP.LT.AND P1,PT,R8,RZ,!PT; SEL R20,R9,0x1,P1;',
            'FSETP.LT.FTZ.AND P1,PT,R8,RZ,PT; SEL R20,R9,0x1,P1;',
            'FSETP.LT.AND P1,PT,R8,RZ,PT; SEL R20,R9,0x2,P1;',
            'FSETP.GT.AND P1,PT,R8,RZ,PT; PLOP3.LUT P2,P0,!P1,PT,0x3c;',
            'FSETP.GT.AND P1,PT,R8,RZ,PT; PLOP3.LUT P2,P1,P0,PT,0x3c;',
            'ISETP.GE.U32.AND P1,PT,R8,RZ,PT; SEL R20,R8,R9,P1;',
            'ISETP.GE.AND P1,PT,R8,RZ,PT; SEL R20,R8,R9,!P1;',
            'SEL R12,R15,0x1,P0; IADD R20,PT,R12,R8;',
            'IADD R12,PT,R8,R15; FADD R20,R12,R10;',
            'IADD R12,PT,R8,R15; FADD R20,R12,-|R10|;',
            'SEL R12,R8,R9,!P0; FMUL R20,R12,0f27800000;',
            'SEL R12,R8,R9,P0; FMUL R20,R12,0f3F800000;',
            'LOP3.LUT R12,R8,0x80000000,RZ,0x3c,PT; FFMA R20,R12,R9,R10;',
            'LOP3.LUT R12,R8,0x80000000,RZ,0x3c,!PT; FFMA R20,R12,-R9,R10;',
            'LOP3.LUT R12,R8,R9,RZ,0x3c,PT; ISETP.GE.AND P1,PT,R12,RZ,PT;',
            'LOP3.LUT R12,R15,0x2,RZ,0xfc,!PT; IADD R20,PT,R8,R12;',
            'SHF.R.U32.HI R12,RZ,0x1f,R8; LOP3.LUT R20,R12,0x1,RZ,0xfc,!PT;',
        ):
            with self.subTest(source=source):
                self.unchanged(source)

    def test_probe_builds(self):
        for cases in (tuple(core_pairs()), tuple(math_pairs())):
            with self.subTest(first=cases[0].name):
                spec = build(cases, 3, 40, (*PRIMARY, MATH))
                self.assertNotEqual(image(*spec), image(*spec, 8, 1))

    @unittest.skipUnless(GPU, 'pass --gpu on an sm_120 device')
    def test_large_grid(self):
        pairs = tuple(math_pairs())
        grid = 1024
        for pad, base in ((0, 8), (5, 40)):
            spec = build(pairs, pad, base, (*PRIMARY, MATH))
            stride = 8 * len(pairs) * THREADS
            data = inputs(137 + pad)
            gold = run(CudaModule(image(*spec, 8, 1)), 1, data, stride)
            for group in (None, 0, 1):
                with self.subTest(pad=pad, base=base, end_group=group):
                    mod = CudaModule(image(*spec, None, group))
                    self.assertTrue(run(mod, grid, data, stride * grid) == gold * grid)


if __name__ == '__main__':
    unittest.main()
