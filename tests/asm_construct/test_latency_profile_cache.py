"""Profile cache invalidation, ownership and concurrent schedule isolation."""
from concurrent.futures import ThreadPoolExecutor
import gc
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from weakref import ref

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import import_sass
from assembler.catalog_v2 import sm120_backend
from assembler.sass_latencies import _compiled_rules


def spec(cycles, name='probe'):
    return json.dumps(dict(format='sass-raw-gap-rules-v1', target='sm120', rules=[
        dict(id=name, when=dict(placement='adjacent_in_block'), gap_cycles=cycles,
             producer=dict(variant='imad__RRR_RRR', access=dict(slot='Rd')),
             consumer=dict(variant='imad__RRR_RRR', access=dict(slot='Ra', modifiers={'negate': False}),
                           operands={'Rb': {'modifiers': {'negate': False}}}),
             evidence=['CPU-only test'])]))


class ProfileCache(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = sm120_backend()[0]
        cls.db = cls.catalog.db
        cls.base = cls.db['latency_model']
        cls.raw = import_sass('IMAD R3,R1,R2,R4; IMAD R7,R3,R0,R8; EXIT;')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, 'profile.json')
        self.path.write_text(spec(4))
        _compiled_rules.cache_clear()
        self.addCleanup(_compiled_rules.cache_clear)

    def model(self, path=None):
        return self.base.with_raw_gap_rules(path or self.path, self.db, catalog=self.catalog)

    def test_hot_reload(self):
        before = self.path.stat()
        first = self.raw.schedule(latency_profile=self.path)
        self.assertEqual(first.instructions[0].controls['stall'], 4)
        first.verify_schedule(latency_profile=self.path)
        self.assertEqual(_compiled_rules.cache_info().misses, 1)
        self.path.write_text(spec(5))
        os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(before.st_size, self.path.stat().st_size)
        with self.assertRaisesRegex(ValueError, 'requires 5 cycles'):
            first.verify_schedule(latency_profile=self.path)
        second = self.raw.schedule(latency_profile=self.path)
        self.assertEqual(second.instructions[0].controls['stall'], 5)
        self.path.write_text('{')
        with self.assertRaises(json.JSONDecodeError):
            self.raw.schedule(latency_profile=self.path)
        self.path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.raw.schedule(latency_profile=self.path)
        self.assertEqual(self.raw.schedule().instructions[0].controls['stall'], 6)

    def test_readonly_tables(self):
        src = [self.path, ROOT / 'assembler/latencies/sm120.kernel-pairs.json']
        a, b = self.model(src).raw_rules, self.model(src).raw_rules
        self.assertIsNot(a, b)
        self.assertIs(a.endpoints, b.endpoints)
        variant = 'imad__RRR_RRR'
        _, _, _, roles, access, others = a.endpoints[variant][1]
        with self.assertRaises(AttributeError):
            roles.add('Rb')
        with self.assertRaises(TypeError):
            access['modifiers']['negate'] = True
        with self.assertRaises(TypeError):
            others[0][1]['modifiers']['negate'] = True
        with self.assertRaises(TypeError):
            a.decoupled_reads['x'] = ()
        with self.assertRaises(TypeError):
            next(iter(a.enums.values()))['x'] = 0
        a.endpoints = {}
        self.assertIn(variant, b.endpoints)
        self.assertIs(b.endpoints, self.model(src).raw_rules.endpoints)
        self.assertIsNone(self.base.raw_rules)

    def test_overlay_lifetime(self):
        model = self.model()
        weak = ref(model)
        src, dst = ('IMAD', 'Rd', frozenset()), ('IMAD', 'Ra', frozenset())
        model.selectors(*src)
        model.gap('TRUE', 'GPR', src, dst)
        model.gap_to_unknown('TRUE', 'GPR', src)
        del model
        gc.collect()
        self.assertIsNone(weak())

    def test_catalog_lifetime(self):
        class Catalog:
            pass

        other = Catalog()
        other.db = self.db
        first = self.model()
        second = self.base.with_raw_gap_rules(self.path, self.db, catalog=other)
        self.assertIsNot(first.raw_rules.endpoints, second.raw_rules.endpoints)
        weak = ref(other)
        del other
        gc.collect()
        self.assertIsNone(weak())

    def test_boundary_and_custom_db(self):
        for i in range(12):
            self.path.write_text(spec(4, f'probe{i}'))
            self.model()
        info = _compiled_rules.cache_info()
        self.assertEqual(info.misses, 12)
        self.assertEqual(info.currsize, info.maxsize)
        empty = dict(self.db, variants=[])
        with self.assertRaisesRegex(ValueError, 'does not match'):
            self.base.with_raw_gap_rules(self.path, empty, catalog=self.catalog)
        with self.assertRaisesRegex(ValueError, 'unknown variant'):
            self.base.with_raw_gap_rules(self.path, empty)

    def test_parallel(self):
        second = self.path.with_name('other.json')
        second.write_text(spec(5))

        def run(path):
            f = self.raw.schedule(latency_profile=path)
            f.verify_schedule(latency_profile=path)
            return f.instructions[0].controls['stall']

        with ThreadPoolExecutor(max_workers=4) as pool:
            got = list(pool.map(run, [self.path, second] * 24))
        self.assertEqual(got, [4, 5] * 24)
        self.assertEqual(_compiled_rules.cache_info().currsize, 2)


if __name__ == '__main__':
    unittest.main()
