"""Prioritize the acyclic prefix for cross-block stall deficits."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import import_sass
from assembler.cfg_schedule import ShortGap, _repair_gap
from assembler.event_schedule import _acyclic_prefix
from assembler.operand import Sched
from assembler.sass_cfg import machine_control_flow
from assembler.stall_solver import StallCapacityError


class EntryPriority(unittest.TestCase):
    def test_acyclic_prefix(self):
        def prefix(code):
            return _acyclic_prefix(machine_control_flow(import_sass(code), 'require'))
        # The first arm may enter the loop at either point. A second loop
        # follows a single-exit bridge. Only the first two PCs form a prefix.
        self.assertEqual(prefix('''
            @P0 BRA #label(header);
            NOP;
            #def_label(header)
            NOP;
            @P1 BRA #label(header);
            NOP;
            #def_label(second)
            NOP;
            @P2 BRA #label(second);
            EXIT;'''), {0, 1})
        self.assertFalse(prefix('NOP; @P0 BRA #label(exit); NOP; #def_label(exit) EXIT;'))
        self.assertFalse(prefix('#def_label(top) NOP; @P0 BRA #label(top); EXIT;'))

    def test_stall_placement(self):
        for branch in ('@P0 BRA ', 'BRA.U UP0, '):
            f = import_sass('IADD R0, PT, R2, R3; #def_label(loop) NOP; '
                            'IADD R4, PT, R0, R3; ' + branch + '#label(loop); EXIT;')
            for mode in ('conservative', 'bounded', 'grouped'):
                with self.subTest(branch=branch, mode=mode):
                    trial = f.schedule(cfg_scoreboards=mode)
                    waits = [i.controls['stall'] for i in trial.instructions]
                    self.assertEqual(waits[:2], [5, 1] if mode == 'grouped' else [1, 5])
                    trial.verify_schedule()
                    trial.randomize_schedule(seed=3).verify_schedule()

    def test_partial_capacity(self):
        # Two prefix slots, then two inside the loop. Respect the ceilings
        # and retain right-to-left allocation within both priority classes.
        controls = [Sched(stall=1) for _ in range(5)]
        path = (0, 1, 2, 3, 4)
        limits = [3, 4, 5, 6, 15]
        _repair_gap(ShortGap(path, 12, 'probe'), controls, limits, {0, 1})
        self.assertEqual([c.stall for c in controls], [3, 4, 1, 4, 1])
        with self.assertRaises(StallCapacityError) as failure:
            _repair_gap(ShortGap(path, 21, 'probe'), controls, limits, {0, 1})
        self.assertEqual(failure.exception.path, path)
        self.assertEqual(failure.exception.deficit, 3)
        self.assertEqual(controls[4].stall, 1)


if __name__ == '__main__':
    unittest.main()
