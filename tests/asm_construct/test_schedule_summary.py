"""Keep aggregate performance comparisons paired and tied to one snapshot."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.sm120_schedule.summarize import overview, summarize


def report(label, key):
    versions = dict(native={'samples_us': [1, 100, 3]})
    versions[key] = {'samples_us': [2, 100, 12]}
    case = {'timings': {'8': {'versions': versions}}}
    return dict(device='GPU', nvcc='tool', pairs=3, batch=4, driver_api=1,
                latency_sha256={'kernel': 'sha'}, cases={label: case}, seed=8)


class SummaryTests(unittest.TestCase):
    def test_paired_median(self):
        # Median(2, 1, 4) is 2. Dividing the raw medians gives 12 / 3.
        sample = report('sum', 'tuned')
        self.assertEqual(summarize([sample], emit=lambda *args: None),
                         {('sum', '8'): {'tuned': 2.}})

    def test_interval_uses_requested_candidate(self):
        raw = report('atomic', 'tuned')
        raw['cases']['atomic']['timings']['8']['versions']['serial'] = {'samples_us': [1, 50, 3]}
        table = []
        summarize([raw], focus='serial', emit=lambda *cells: table.append(cells))
        self.assertEqual(table[0][-1], 'serial P10–P90')
        self.assertEqual(table[2][-1], '0.500–1.000')
        with self.assertRaisesRegex(ValueError, 'expected a candidate'):
            summarize([raw], relative_to='serial', focus='serial')

    def test_reject_mixed_samples(self):
        raw = report('sum', 'tuned')
        for key, value in (('device', 'CPU'), ('pairs', 2), ('batch', 5)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'incompatible'):
                summarize([raw, dict(raw, seed=9, **{key: value})])
        with self.assertRaisesRegex(ValueError, 'repeated seed'):
            summarize([raw, raw])
        variants = raw['cases']['sum']['timings']['8']['versions']
        for values in ([], [4], [float('nan'), 1, 2], [1, 0, 1]):
            variants['tuned']['samples_us'] = values
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, 'invalid samples'):
                summarize([raw], emit=lambda *args: None)

    def test_overview_keeps_coverage(self):
        core = report('sum', 'tuned')
        direct = report('div', 'llvm_tuned')
        direct['driver_sha256'] = 'driver'
        direct['cases']['mul'] = deepcopy(direct['cases']['div'])
        direct['cases']['mul']['timings']['8']['versions']['llvm_tuned']['samples_us'] = [0.5, 50, 1.5]
        stream = StringIO()
        with redirect_stdout(stream):
            overview({('controls',): [core], ('direct',): [direct]})
        table = stream.getvalue()
        self.assertIn('| tuned | 1 | 1 | 2.000 |', table)
        self.assertIn('| llvm_tuned | 2 | 2 | 1.000 |', table)

    def test_overview_rejects_mixed_snapshots(self):
        base = dict(report('sum', 'llvm_tuned'), driver_sha256='A')
        for key, value in [('seed', 12), ('driver_sha256', 'B'), ('latency_sha256', {}), ('nvcc', 'B')]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'overview'):
                overview({('first',): [base], ('second',): [dict(base, **{key: value})]})
        with self.assertRaisesRegex(ValueError, 'one native comparison'):
            overview({('a', 'v1'): [base], ('a', 'v2'): [base]})

    def test_overview_pairs_arms_before_aggregating(self):
        core = report('sum', 'tuned')
        core['cases']['sum']['timings']['8']['versions']['auto'] = {'samples_us': [1, 100, 12]}
        groups = {('controls',): [core], ('direct',): [report('div', 'llvm_tuned')]}
        stream = StringIO()
        with redirect_stdout(stream):
            overview(groups, ratios=('tuned/auto', 'native/tuned', 'llvm_tuned/native'))
        # Median(tuned/native) / median(auto/native) is 2, median(tuned/auto) is 1.
        table = stream.getvalue()
        self.assertIn('| tuned/auto | 1 | 1 | 1.000 |', table)
        self.assertIn('| native/tuned | 1 | 1 | 0.500 |', table)
        self.assertIn('| llvm_tuned/native | 1 | 1 | 2.000 |', table)
        for ratio in ('tuned', 'native/', 'tuned/tuned', 'tuned/auto/native'):
            with self.subTest(ratio=ratio), self.assertRaisesRegex(ValueError, 'distinct'):
                overview(groups, ratios=(ratio,))
        with self.assertRaisesRegex(ValueError, 'no paired samples'):
            overview(groups, ratios=('tuned/auto', 'llvm_tuned/auto'))


if __name__ == '__main__':
    unittest.main()
