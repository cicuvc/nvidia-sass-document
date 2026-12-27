"""A saved direct kernel must regenerate the original image without invoking LLVM."""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import assemble_kernel
from experiments.sm120_schedule.compare_llvm import include_prior, save_tuned


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, 'prior.json.gz')
        self.sass = '#fn probe() {\n    EXIT;[7:7:{}:1:0]\n}'
        self.cubin = assemble_kernel(self.sass).code
        self.report = dict(suite='test', driver_sha256='old', latency_sha256={'rule': 'a'},
                           cases={'probe': dict(ir_sha256='source', direct={})})
        self.snapshot = {'probe': dict(ir_sha256='source', sass=self.sass,
                                       metadata={'sha256': sha256(self.cubin).hexdigest()})}
        self.images = {'probe': {}}

    def test_reassemble(self):
        save_tuned(self.report, self.snapshot, self.path)
        baseline = self.path.read_bytes()
        save_tuned(self.report, self.snapshot, self.path)
        self.assertEqual(baseline, self.path.read_bytes())
        current = dict(self.report, driver_sha256='new', latency_sha256={'rule': 'b'})
        include_prior(current, self.images, self.path)
        self.assertEqual(self.cubin, self.images['probe']['llvm_prior'])
        self.assertEqual(current['prior_driver_sha256'], 'old')
        self.assertEqual(current['prior_latency_sha256'], {'rule': 'a'})

    def test_changed_ir(self):
        save_tuned(self.report, self.snapshot, self.path)
        self.report['cases']['probe']['ir_sha256'] = 'different'
        with self.assertRaisesRegex(ValueError, 'mismatched LLVM input'):
            include_prior(self.report, self.images, self.path)

    def test_changed_machine_code(self):
        self.snapshot['probe']['sass'] = self.sass.replace(':1:0]', ':2:0]')
        save_tuned(self.report, self.snapshot, self.path)
        with self.assertRaisesRegex(ValueError, 'cubin hash mismatch'):
            include_prior(self.report, self.images, self.path)


if __name__ == '__main__':
    unittest.main()
