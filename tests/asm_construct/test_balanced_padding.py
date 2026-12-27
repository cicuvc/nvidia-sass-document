"""Stall capacity repair can retract optional marks before requesting padding."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import ReuseConstraintError, import_sass
from assembler.sass_schedule import allocate_controls
from assembler.stall_solver import StallCapacityError


MMA = 'HMMA.16816.F32.BF16 {R4,R5,R6,R7}, {R0,R1,R2,R3}, {R10,R11}, {R4,R5,R6,R7};'
SHORT = f'{MMA} NOP; {MMA}'
MIXED = f'{SHORT} NOP; NOP; {MMA} EXIT;'
INDEPENDENT = ('HMMA.16816.F32.BF16 {R12,R13,R14,R15}, {R16,R17,R18,R19}, '
               '{R10,R11}, {R20,R21,R22,R23};')


def stalls(trial):
    return [i.controls['stall'] for i in trial.instructions]


class BalancedPadding(unittest.TestCase):
    def test_batch(self):
        for seed in (None, 0, 7):
            with self.subTest(seed=seed):
                # Nonzero first PC, 32 independent too-short intervals.
                f = import_sass('BRA #label(body);\n#def_label(body)\n'
                                + (MMA + ' NOP; ')*32 + MMA + ' EXIT;')
                with self.assertRaises(StallCapacityError) as failure:
                    f.schedule(reuse=True)
                self.assertEqual(len(failure.exception.local_deficits), 32)
                self.assertEqual(failure.exception.path, (1, 2, 3))
                self.assertEqual(failure.exception.deficit, 3)
                with patch('assembler.sass_schedule.allocate_controls', wraps=allocate_controls) as solve:
                    trial = f.schedule(reuse='balanced', scoreboard_seed=seed)
                self.assertEqual(solve.call_count, 2)
                self.assertEqual(trial.encode(), f.schedule(scoreboard_seed=seed).encode())
                self.assertEqual(stalls(trial)[1:65], [14, 15]*32)
                self.assertFalse(any(i.reuse_mask for i in f.instructions))
                trial.verify_schedule()
                trial.randomize_schedule(seed=42).verify_schedule()

    def test_end_excluded(self):
        for constraint in ({}, {2: 'Rb'}):
            with self.subTest(required=constraint):
                # The next read can use the second producer's Rb immediately.
                f = import_sass(f'{SHORT} {INDEPENDENT} EXIT;', required_reuse=constraint)
                trial = f.schedule(reuse='balanced', cfg_scoreboards='grouped')
                self.assertEqual(trial.instructions[0].reuse_slots, ())
                self.assertEqual(trial.instructions[2].reuse_slots, ('Rb',))
                self.assertEqual(stalls(trial)[:2], [14, 15])
                if constraint:
                    self.assertEqual(len(trial.plan_reuse(add=False).required), 1)
                trial.verify_schedule()

    def test_next_group(self):
        # Two intervening NOPs would end this separate group unless it
        # contains a required hint. In either case its stalls stay local.
        for required in (False, True):
            f = import_sass(MIXED, required_reuse={2: 'Rb'} if required else {})
            trial = f.schedule(reuse='balanced', cfg_scoreboards='grouped')
            self.assertEqual(stalls(trial)[:2], [14, 15])
            self.assertEqual(sum(stalls(trial)[2:5]), 29)
            self.assertEqual(trial.instructions[2].reuse_slots, ('Rb',) if required else ())
            if required:
                self.assertTrue(all(i.controls['yield_val'] == 0 for i in trial.instructions[2:5]))
            trial.verify_schedule()

    def test_native_mark(self):
        f = import_sass(SHORT.replace(';', ';[7:7:{}:1:0:2]', 1))
        with self.assertRaises(StallCapacityError):
            f.schedule(reuse='balanced')
        self.assertEqual(f.instructions[0].reuse_slots, ('Rb',))

    def test_hard_mark(self):
        f = import_sass(SHORT, required_reuse={0: 'Rb'})
        with self.assertRaises(ReuseConstraintError) as failure:
            f.schedule(reuse='balanced')
        self.assertEqual(failure.exception.code, 'stall-range')

    def test_unfixable_subrange_still_needs_padding(self):
        f = import_sass(f'{SHORT} {MMA}')
        with self.assertRaises(StallCapacityError) as failure:
            f.schedule(reuse='balanced')
        self.assertEqual(failure.exception.path, (2, 3))
        self.assertEqual(failure.exception.deficit, 14)


if __name__ == '__main__':
    unittest.main()
