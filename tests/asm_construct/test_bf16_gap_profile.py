"""Adjacent packed BF16 RAW through the first multiplier. Add --gpu on sm_120."""
from array import array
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

GPU = '--gpu' in sys.argv
if GPU:
    sys.argv.remove('--gpu')
PROFILE = ROOT / 'assembler/latencies/sm120.scalar-pairs.json'
OP = 'HFMA2.BF16_V2'
FIRST = f'{OP} R12,R8,R9,R10;'
SECOND = f'{OP} R13,R12,R9,R10;'
THREADS, GRID, REPS = 128, 1024, 33
CASES = ((12, 12, 9, 10), (13, 13, 14, 15), (12, 13, 14, 15), (13, 12, 9, 10))


class Rules(unittest.TestCase):
    def test_first_multiplier(self):
        f = import_sass(FIRST + SECOND)
        self.assertEqual(f.schedule().instructions[0].controls['stall'], 5)
        for reuse in (False, 'balanced'):
            trial = f.schedule(latency_profile=PROFILE, reuse=reuse)
            trial.verify_schedule(latency_profile=PROFILE)
            self.assertEqual(trial.instructions[0].controls['stall'], 4)
            controls = [i.complete_controls() for i in trial.instructions]
            controls[0].stall = 3
            with self.assertRaisesRegex(ValueError, 'sm120-hfma2-bf16-chain'):
                f._with_controls(controls).verify_schedule(latency_profile=PROFILE)

    def test_unmatched(self):
        for text in (
                '@P0 ' + FIRST + SECOND, FIRST + '@P1 ' + SECOND,
                FIRST + 'NOP;' + SECOND,
                FIRST.replace(OP, 'HFMA2') + SECOND, FIRST + SECOND.replace(OP, 'HFMA2'),
                FIRST + SECOND.replace('R12,R9', 'R9,R12'),
                FIRST + SECOND.replace('R12,R9,R10', 'R10,R9,R12'),
                FIRST + SECOND.replace('R9', 'R12'),
                FIRST + SECOND.replace('R12', 'R12.H0_H0'),
                FIRST.replace('R9', '-R9') + SECOND, FIRST + SECOND.replace('R10', '|R10|'),
                '@P0 BRA #label(join);' + FIRST + '#def_label(join) ' + SECOND + ' EXIT;'):
            with self.subTest(text=text):
                f = import_sass(text)
                self.assertEqual(f.schedule().encode(), f.schedule(latency_profile=PROFILE).encode())


def fp(word):
    return struct.unpack('<f', struct.pack('<I', word << 16))[0]


def data(seed):
    """RNE scalar oracle. Controlled magnitudes keep the unrounded FMA exact."""
    rng = random.Random(seed)
    inputs, outputs = array('I'), array('I')
    for _ in range(THREADS):
        words = [0, 0, 0, 0]
        answer = 0
        for shift in (0, 16):
            sign = rng.getrandbits(1) << 15
            row = (sign | rng.randint(0x3f00, 0x407f), rng.randint(0x3f78, 0x3f82),
                   sign | rng.randint(0x3d80, 0x3f7f))
            for k, word in enumerate(row):
                words[k] |= word << shift
            value, b, c = map(fp, row)
            for _ in range(REPS):
                u, = struct.unpack('<I', struct.pack('<f', value*b + c))
                rounded = (u + 0x7fff + ((u >> 16) & 1)) >> 16
                value = fp(rounded)
            answer |= rounded << shift
        inputs.extend(words)
        outputs.append(answer)
    return inputs.tobytes() * GRID, outputs.tobytes()


def source(pad):
    lines = [
        '#fn bf_chain(src<8>, dst<8>) {',
        'S2R R0, SR_TID.X;', 'S2R R1, SR_CTAID.X;',
        'LDC.64 {R2,R3}, #param(src);', 'LDC.64 {R4,R5}, #param(dst);',
        f'IMAD R0, R1, {THREADS}, R0;',
        'IMAD.WIDE.U32 {R2,R3}, R0, 16, {R2,R3};',
        'IMAD.WIDE.U32 {R4,R5}, R0, 4, {R4,R5};',
        'LDG.E.128 {R8,R9,R10,R11}, [{R2,R3}];',
        'MOV R14,R9;', 'MOV R15,R10;', *['NOP;']*pad,
    ]
    for case, (x, y, b, c) in enumerate(CASES):
        lines.append(f'MOV R{x}, R8;')
        for _ in range(REPS):
            lines.append(f'{OP} R{y}, R{x}, R{b}, R{c};')
            x, y = y, x
        lines.append(f'STG.E [{{R4,R5}}+{4*case*THREADS*GRID}], R{x};')
    return '\n'.join([*lines, 'EXIT;', '}'])


@unittest.skipUnless(GPU, 'pass --gpu on an sm_120 device')
class Device(unittest.TestCase):
    def module(self, text, reuse):
        trial = import_sass(text).schedule(latency_profile=PROFILE, reuse=reuse)
        trial.verify_schedule(latency_profile=PROFILE)
        count = 0
        for a, b in zip(trial.instructions, trial.instructions[1:]):
            if a.mnemonic == b.mnemonic == 'HFMA2':
                self.assertEqual(a.controls['stall'], 4)
                self.assertFalse(b.controls['req_bits'])
                count += 1
        self.assertEqual(count, len(CASES)*(REPS-1))
        controls = iter(_bracket(i.complete_controls()) for i in trial.instructions)
        image = assemble_kernel(re.sub(';', lambda _: ';' + next(controls), text), strict_deps=True)
        self.assertEqual(image.encoded, trial.encode())
        return CudaModule(image.code)

    def test_chain(self):
        poison = b'\xad' * (4*THREADS*GRID*len(CASES))
        for pad in range(4):
            for reuse in (False, 'balanced'):
                mod = self.module(source(pad), reuse)
                src = mod.devmem_alloc(16*THREADS*GRID)
                dst = mod.devmem_alloc(len(poison))
                try:
                    for seed in range(3):
                        inputs, expected = data(100*pad + seed)
                        mod.device_write(src, inputs)
                        for width in (32, THREADS):
                            with self.subTest(pad=pad, reuse=reuse, seed=seed, width=width):
                                mod.device_write(dst, poison)
                                mod.launch('bf_chain', grid=(GRID,), block=(width,), args=[src, dst])
                                mod.synchronize()
                                got = mod.device_read(dst, len(poison))
                                row = expected[:4*width] + poison[:4*(THREADS-width)]
                                self.assertTrue(got == row * GRID * len(CASES))
                finally:
                    mod.devmem_free(src)
                    mod.devmem_free(dst)


if __name__ == '__main__':
    unittest.main()
