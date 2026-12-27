"""Independent local capacity witnesses for a physical padding pass."""
import itertools
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler.stall_solver import Gap, StallCapacityError, solve_stalls


class Padding(unittest.TestCase):
    def test_chain(self):
        # Consecutive intervals share endpoints but no stall fields.
        n = 64
        gaps = [Gap(i, i+1, 29, 'tensor') for i in reversed(range(n-1))]
        gaps.append(Gap(n-1, n, 28, 'store'))
        with self.assertRaisesRegex(StallCapacityError, 'instructions 15 -> 16') as failure:
            solve_stalls([1]*(n+1), iter(gaps), pc_base=15)
        exc = failure.exception
        self.assertEqual((exc.path, exc.deficit, exc.reason), exc.local_deficits[0])
        self.assertEqual(exc.local_deficits, tuple(
            ((15+i, 16+i), 14, 'tensor') for i in range(n-1)
        ) + (((14+n, 15+n), 13, 'store'),))

    def test_cfg_fallback(self):
        error = StallCapacityError('backedge', [5, 6, 0, 1], 1, 'loop')
        self.assertEqual(error.local_deficits, (((5, 6, 0, 1), 1, 'loop'),))
        self.assertEqual(str(error), 'backedge')

    def test_disjoint_ranges(self):
        # Compare every subset of 10 candidate edges against exhaustive
        # disjoint subsets. Widths include both a fixed zero and a reuse cap.
        caps = (11, 0, 15, 9, 15)
        spans = tuple(itertools.combinations(range(len(caps)), 2))
        for bits in range(1, 1 << len(spans)):
            edges = [Gap(a, b, sum(caps[a:b]) + (k+1 if bits & 1 << k else 0), str(k))
                     for k, (a, b) in enumerate(spans)]
            with self.assertRaises(StallCapacityError) as failure:
                solve_stalls([1, 0, 1, 2, 1], reversed(edges), ceilings=caps, pc_base=24)
            deficits = failure.exception.local_deficits
            available = [set(range(a, b)) for k, (a, b) in enumerate(spans) if bits & 1 << k]
            maximum = max(n for n in range(1, len(caps))
                          if any(len(set().union(*subset)) == sum(map(len, subset))
                                 for subset in itertools.combinations(available, n)))
            self.assertEqual(len(deficits), maximum)
            start = 0
            for path, missing, reason in deficits:
                k = int(reason)
                self.assertTrue(bits & 1 << k)
                a, b = spans[k]
                self.assertGreaterEqual(a, start)
                self.assertEqual(path, tuple(range(24+a, 25+b)))
                self.assertEqual(missing, k+1)
                start = b


if __name__ == '__main__':
    unittest.main()
