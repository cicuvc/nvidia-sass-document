"""Opt-in issue-group preference for independent multiply-add loops."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import import_sass
from experiments.sm120_schedule.check_backedge import kernel


def branch_timing(function):
    site, = [i for i in function.instructions if i.mnemonic == 'BRA']
    return site.controls['stall'], site.controls['yield_val']


class BackedgeTiming(unittest.TestCase):
    def test_measured_family(self):
        for op in ('FFMA', 'IMAD'):
            for chains, groups in ((2, 1), (6, 1), (8, 2), (12, 1), (16, 2), (8, 8)):
                with self.subTest(op=op, chains=chains, groups=groups):
                    source = import_sass(kernel(op, chains, groups))
                    for policy in ('conservative', 'bounded'):
                        original = source.schedule(cfg_scoreboards=policy)
                        self.assertEqual(branch_timing(original), (1, 0))
                    for reuse in (False, 'balanced'):
                        trial = source.schedule(cfg_scoreboards='grouped', reuse=reuse)
                        self.assertEqual(branch_timing(trial), (6, 1))
                        trial.verify_schedule()
                        trial.randomize_schedule(seed=chains).verify_schedule()
                        # W1 is legal for verification of a shorter supplied schedule.
                        words = [i.complete_controls() for i in trial.instructions]
                        branch, = [i for i in trial.instructions if i.mnemonic == 'BRA']
                        words[branch.id].stall, words[branch.id].yield_val = 1, 0
                        trial._with_controls(words).verify_schedule()

    def test_other_delays(self):
        for chains, groups, delay in ((1, 16, 7), (2, 8, 4), (4, 4, 2)):
            source = import_sass(kernel('FFMA', chains, groups))
            self.assertEqual(branch_timing(source.schedule(cfg_scoreboards='grouped'))[0], delay)

    def test_exclusions(self):
        text = kernel('FFMA', 16, 2)
        for variant in (
            text.replace('BRA.U UP0,', '@P0 BRA.U UP0,'),
            text.replace('BRA.U UP0,', 'BRA.U P2, UP0,'),
            text.replace('BRA.U UP0,', 'BRA.U UP1,'),
            text.replace('BRA.U UP0,', '@P0 BRA '),
            text.replace('FFMA R20,', '@P0 FFMA R20,'),
            text.replace('FFMA R28,R28,R10', 'FFMA R28,R28,R16'),
            text.replace('FFMA R20,R20', 'FFMA R20,R12'),
            text.replace('FFMA R20,', 'S2R R14, SR_TID.X; FFMA R20,'),
            text.replace('FFMA R20,', 'IADD R14,PT,R4,R5; FFMA R20,'),
        ):
            source = import_sass(variant)
            trial = source.schedule(cfg_scoreboards='grouped')
            self.assertEqual(branch_timing(trial), (1, 0), variant)
            trial.verify_schedule()


if __name__ == '__main__':
    unittest.main()
