"""Adjacent sm_120 scalar forwarding pairs. Add --gpu to check numerical chains."""

from dataclasses import dataclass
from pathlib import Path
import random
import re
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_kernel, import_sass
from assembler.sass_schedule import _bracket


PROFILE = ROOT / 'assembler/latencies/sm120.scalar-pairs.json'
GPU = '--gpu' in sys.argv
if GPU:
    sys.argv.remove('--gpu')
MASK = 0xffffffff
COUNT, REPS, GRID = 128, 12, 1024


@dataclass(frozen=True)
class Pair:
    name: str
    first: str
    second: str
    gap: int

    def run(self, x, a, b, amount):
        def step(x):
            if self.name.startswith('imad'):
                return a*b + x if self.name == 'imad-c' else x*a + b
            return x+a+b

        if self.name.startswith(('imad', 'iadd3')):
            return step(step(x)) & MASK
        if self.name.startswith('rotate'):
            return (((x << amount) | (x >> (32-amount))) ^ a) & MASK
        if self.name == 'xor-imad':
            return ((x ^ a) * amount + b) & MASK
        if self.name == 'iadd-imad':
            return (x + a + b * amount) & MASK
        if self.name == 'iadd-lea':
            return (x + a + (b << amount)) & MASK
        raise ValueError(self.name)

    def body(self, left='R12', right='R13', amount=13):
        return (self.first + '; ' + self.second + ';').format(x=left, y=right, n=amount)


def chains():
    for slot, args in zip('abc', ('{x},R9,R10', 'R9,{x},R10', 'R9,R10,{x}'), strict=True):
        for name, op, prefix in [('imad', 'IMAD', ''), ('iadd3', 'IADD3', 'PT,PT,')]:
            first = op + ' {y},' + prefix + args
            second = op + ' {x},' + prefix + args.replace('{x}', '{y}')
            yield Pair(f'{name}-{slot}', first, second, 4)
    for slot, args in [('a', '{y},R9'), ('b', 'R9,{y}')]:
        yield Pair('rotate-' + slot, 'SHF.L.W.U32.HI {y},{x},{n},{x}',
                   'LOP3.LUT {x},' + args + ',RZ,0x3c,!PT', 4)
    yield Pair('xor-imad', 'LOP3.LUT {y},{x},R9,RZ,0x3c,!PT', 'IMAD {x},{y},{n},R10', 5)
    yield Pair('iadd-imad', 'IADD {y},PT,{x},R9', 'IMAD {x},R10,{n},{y}', 5)
    yield Pair('iadd-lea', 'IADD {y},PT,{x},R9', 'LEA {x},R10,{y},{n}', 5)


PAIRS = tuple(chains())


class RuleTests(unittest.TestCase):
    def test_scoped_reductions(self):
        for pair in PAIRS:
            with self.subTest(pair=pair.name):
                f = import_sass(pair.body())
                self.assertEqual(f.schedule().instructions[0].controls['stall'], 6)
                g = f.schedule(latency_profile=PROFILE)
                g.verify_schedule(latency_profile=PROFILE)
                self.assertEqual(g.instructions[0].controls['stall'], pair.gap)
                with self.assertRaisesRegex(ValueError, 'requires 6 cycles'):
                    g.verify_schedule()
                controls = [i.complete_controls() for i in g.instructions]
                controls[0].stall -= 1
                with self.assertRaisesRegex(ValueError, 'sm120-'):
                    g._with_controls(controls).verify_schedule(latency_profile=PROFILE)

    def test_guards_and_placement(self):
        for pair in PAIRS:
            a, b = pair.body()[:-1].split('; ')
            for site in (f'@P0 {a}; {b};', f'{a}; @!P0 {b};', f'{a}; NOP; {b};'):
                with self.subTest(site=site):
                    f = import_sass(site)
                    self.assertEqual(f.schedule(latency_profile=PROFILE).encode(), f.schedule().encode())

    def test_other_forms(self):
        for site in (
            'IMAD.U32 R4,R4,R5,R6; IMAD R4,R4,R5,R6;',
            'IMAD R4,R4,R5,R6; IMAD R4,R4,R5,-R6;',
            'IADD3 R4,P0,PT,R4,R5,R6; IADD3 R4,PT,PT,R4,R5,R6;',
            'IADD3 R4,PT,PT,R4,R5,R6; IADD3 R4,PT,PT,R4,-R5,R6;',
            'SHF.R.W.U32 R4,R4,13,R4; LOP3.LUT R5,R4,R6,RZ,0x3c,!PT;',
            'SHF.L.W.U32.HI R4,R4,13,R4; LOP3.LUT R5,R4,R6,RZ,0xfc,!PT;',
            'LOP3.LUT R4,R5,R6,RZ,0x3c,!PT; IMAD R5,R6,7,R4;',
            'IADD R4,PT,R1,R2; LEA R3,R4,R6,1;',
            'IADD R4,PT,R1,R2; IMAD R3,R4,1,R6;',
        ):
            with self.subTest(site=site):
                f = import_sass(site)
                self.assertEqual(f.schedule(latency_profile=PROFILE).encode(), f.schedule().encode())


def program(left, right, amount, pad):
    lines = [
        '#fn pairs(src<8>,dst<8>) {', 'S2R R0,SR_TID.X;',
        'LDC.64 {R2,R3},#param(src);', 'LDC.64 {R4,R5},#param(dst);',
        'IMAD.WIDE.U32 {R2,R3},R0,16,{R2,R3};',
        'S2R R1,SR_CTAID.X;', f'IMAD R7,R1,{COUNT * len(PAIRS)},R0;',
        'IMAD.WIDE.U32 {R4,R5},R7,4,{R4,R5};',
        'LDG.E.128 {R8,R9,R10,R11},[{R2,R3}];',
        *['NOP;'] * pad,
    ]
    for i, pair in enumerate(PAIRS):
        lines.append(f'MOV {left},R8;')
        lines.extend([pair.body(left, right, amount)] * REPS)
        lines.append(f'STG.E [{{R4,R5}}+{4*i*COUNT}],{left};')
    return '\n'.join([*lines, 'EXIT;', '}'])


def build(source, **options):
    f = import_sass(source).schedule(**options)
    f.verify_schedule(latency_profile=options.get('latency_profile'))
    controls = iter(_bracket(i.complete_controls()) for i in f.instructions)
    explicit = re.sub(';', lambda _: ';' + next(controls), source)
    result = assemble_kernel(explicit, strict_deps=True)
    if result.encoded != f.encode():
        raise AssertionError('control-code round trip failed')
    return result.code


@unittest.skipUnless(GPU, 'pass --gpu on an sm_120 device')
class DeviceTests(unittest.TestCase):
    def test_chains(self):
        rng = random.Random(731)
        for pad, (left, right, amount) in enumerate((
                ('R12', 'R13', 13), ('R13', 'R12', 1), ('R12', 'R12', 31), ('R13', 'R13', 7))):
            source = program(left, right, amount, pad)
            inputs = [tuple(rng.getrandbits(32) for _ in range(4)) for _ in range(COUNT)]
            expected = []
            for pair in PAIRS:
                for x, a, b, _ in inputs:
                    for _ in range(REPS):
                        x = pair.run(x, a, b, amount)
                    expected.append(x)
            for options in ({}, {'latency_profile': PROFILE}, {'latency_profile': PROFILE, 'reuse': True}):
                with self.subTest(left=left, right=right, amount=amount, options=options):
                    mod = CudaModule(build(source, **options))
                    src = mod.devmem_alloc(16*COUNT)
                    dst = mod.devmem_alloc(4*len(expected)*GRID)
                    try:
                        mod.device_write(src, b''.join(struct.pack('<4I', *row) for row in inputs))
                        for block, grid in ((32, 1), (COUNT, 1), (COUNT, GRID)):
                            size = 4 * len(expected) * grid
                            mod.device_write(dst, b'\xad' * size)
                            mod.launch('pairs', grid=(grid,), block=(block,), args=[src, dst])
                            mod.synchronize()
                            row = [x if j % COUNT < block else 0xadadadad for j, x in enumerate(expected)]
                            gold = struct.pack(f'<{len(row)}I', *row) * grid
                            actual = mod.device_read(dst, size)
                            if actual != gold:
                                i = next(j for j, (x, y) in enumerate(zip(actual, gold)) if x != y) // 4
                                cta, word = divmod(i, len(row))
                                case, lane = divmod(word, COUNT)
                                self.fail(f'{PAIRS[case].name} CTA {cta} lane {lane}, block={block}')
                    finally:
                        mod.devmem_free(src)
                        mod.devmem_free(dst)


if __name__ == '__main__':
    unittest.main()
