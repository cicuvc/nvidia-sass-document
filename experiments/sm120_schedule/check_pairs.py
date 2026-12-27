"""Single-CTA and large-grid data-only checks of sm_120 adjacent RAW controls.

Each image runs one copy of every probe per lane. A W8 reference repeats
the same input tile in each CTA. The no-producer image independently checks
that each output depends on its producer. The math family also records a
deliberately short W4 image to expose differences between grid sizes.
"""

from argparse import ArgumentParser
from array import array
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_kernel, import_sass
from assembler.sass_schedule import _bracket
from experiments.sm120_schedule.benchmark import GUARD, MATH, PRIMARY

THREADS = 128
OUTPUT = '{R20,R21}'
STALL_AND_GROUP = 31 << 41


@dataclass(frozen=True)
class Pair:
    name: str
    first: str
    second: str
    gap: int
    sink: str = ''


def core_pairs():
    # Use the result as data only, even for the IMAD.WIDE cases.
    for op, first in (
        ('imad', 'IMAD X,R8,R9,R10'),
        ('ffma', 'FFMA X,R8,R9,R10'),
        ('iadd', 'IADD X,PT,R8,R9'),
        ('lop3', 'LOP3.LUT X,R8,R9,R10,0x96,!PT'),
    ):
        for role, reg, src in (
            ('hi', 'R13', 'R14,R15,{R12,R13}'),
            ('lo', 'R12', 'R14,R15,{R12,R13}'),
            ('ra', 'R16', 'R16,R15,{R12,R13}'),
        ):
            gap = (2 if role == 'hi' else 4) + (op in ('iadd', 'lop3'))
            yield Pair(f'{op}-wide-{role}', first.replace('X', reg),
                       f'IMAD.WIDE.U32 {OUTPUT},{src}', gap)
    for op, flags in (('IMAD', ''), ('IADD3', 'PT,PT,')):
        for slot, regs in zip('abc', ('R12,R9,R10', 'R8,R12,R10', 'R8,R9,R12'), strict=True):
            yield Pair(f'{op}-{slot}', f'{op} R12,{flags}R8,R9,R10', f'{op} R20,{flags}{regs}', 4)
    yield Pair('wide-iadd', 'IMAD.WIDE.U32 {R12,R13},R8,R9,RZ', 'IADD R20,P0,RZ,-R12', 3)
    xor = 'LOP3.LUT R12,R8,R9,R10,0x96,!PT'
    yield Pair('lop3', xor, 'LOP3.LUT R20,R12,R9,R10,0x96,!PT', 4)
    for op in ('HFMA2', 'HFMA2.BF16_V2'):
        yield Pair(op, f'{op} R12,R8,R9,R10', f'{op} R20,R12,R9,R10', 4)
    for slot, args in (('a', 'R12,R9'), ('b', 'R9,R12')):
        yield Pair(f'rotate-{slot}', 'SHF.L.W.U32.HI R12,R8,13,R8',
                   f'LOP3.LUT R20,{args},RZ,0x3c,!PT', 4)
    add = 'IADD R12,PT,R8,R9'
    yield Pair('lop3-imad', xor, 'IMAD R20,R8,R12,R10', 5)
    yield Pair('iadd', add, 'IADD R20,PT,R12,R10', 5)
    yield Pair('iadd-imad-a', add, 'IMAD R20,R12,R9,R10', 5)
    yield Pair('xor-imad', 'LOP3.LUT R12,R8,R9,RZ,0x3c,!PT', 'IMAD R20,R12,13,R10', 5)
    yield Pair('iadd-imad-c', add, 'IMAD R20,R10,13,R12', 5)
    yield Pair('iadd-lea', add, 'LEA R20,R10,R12,13', 5)
    yield Pair('isetp', 'ISETP.GE.AND P1,PT,R8,2,PT', 'ISETP.NE.OR P2,PT,RZ,RZ,!P1',
               5, 'SEL R20,R8,R9,P2')


def math_pairs():
    # The first ten pairs are the W5 refinements. The rest exercise
    # unchanged W4 and W5 table entries as controls.
    yield Pair('lt-select', 'FSETP.LT.AND P1,PT,R8,RZ,PT', 'SEL R20,R9,0x1,P1', 5)
    yield Pair('gt-xor', 'FSETP.GT.AND P1,PT,R8,RZ,PT', 'PLOP3.LUT P2,P0,P1,PT,0x3c',
               5, 'SEL R20,R8,R9,P2')
    yield Pair('ge-select', 'ISETP.GE.AND P1,PT,R8,RZ,PT', 'SEL R20,R8,R9,P1', 5)
    yield Pair('select-iadd', 'SEL R12,R15,0x1,P0', 'IADD R20,PT,R8,R12', 5)
    yield Pair('iadd-fadd', 'IADD R12,PT,R8,R15', 'FADD R20,R12,-R10', 5)
    yield Pair('select-mul', 'SEL R12,R8,R9,P0', 'FMUL R20,R12,0f27800000', 5)
    yield Pair('neg-ffma', 'LOP3.LUT R12,R8,0x80000000,RZ,0x3c,!PT', 'FFMA R20,R12,R9,R10', 5)
    yield Pair('xor-ge', 'LOP3.LUT R12,R8,R9,RZ,0x3c,!PT', 'ISETP.GE.AND P1,PT,R12,RZ,PT',
               5, 'SEL R20,R8,R9,P1')
    yield Pair('or-iadd', 'LOP3.LUT R12,R15,0x1,RZ,0xfc,!PT', 'IADD R20,PT,R8,R12', 5)
    yield Pair('shift-or', 'SHF.R.S32.HI R12,RZ,0x1f,R8', 'LOP3.LUT R20,R12,0x1,RZ,0xfc,!PT', 5)
    yield Pair('xor-select', 'PLOP3.LUT P1,P0,P3,PT,0x3c', 'SEL R20,R8,R9,P1', 5)
    yield Pair('fadd-ffma', 'FADD R12,R8,-R10', 'FFMA R20,R11,R12,R9', 4)
    yield Pair('mul-select', 'FMUL R12,R8,0f6F800000', 'SEL R20,R12,R9,P0', 5)
    for cmp in ('LT', 'GT'):
        yield Pair('ffma-' + cmp.lower(), 'FFMA R12,R8,R9,R10',
                   f'FSETP.{cmp}.AND P1,PT,R12,RZ,PT', 5, 'SEL R20,R8,R9,P1')
    yield Pair('ffma-xor', 'FFMA R12,R8,R9,R10', 'LOP3.LUT R20,R11,R12,RZ,0x3c,!PT', 5)


def folded_pairs():
    # Model the negative Ra forms introduced by folding fneg in a quotient
    # or sqrt correction. Include the x*x form and dependent source aliases.
    yield Pair('fadd-neg', 'FADD R12,R8,-R10', 'FFMA R20,-R10,R12,R9', 4)
    yield Pair('mul-neg', 'FMUL R12,R8,R9', 'FFMA R20,-R10,R12,R8', 4)
    yield Pair('ffma-neg', 'FFMA R12,R8,R9,R10', 'FFMA R20,-R11,R12,R9', 4)
    yield Pair('neg-ffma', 'FFMA R12,-R8,R9,R10', 'FFMA R20,R12,R11,R9', 4)
    yield Pair('neg-xor', 'FFMA R12,-R8,R9,R10', 'LOP3.LUT R20,R11,R12,RZ,0x3c,!PT', 5)
    for cmp, rb in (('LT', 'R8'), ('GT', 'R9')):
        yield Pair('neg-' + cmp.lower(), f'FFMA R12,-R8,{rb},R10',
                   f'FSETP.{cmp}.AND P1,PT,R12,RZ,PT', 5, 'SEL R20,R8,R9,P1')


def exchange_pairs():
    # Every immediate XOR distance, including the lanes that read themselves.
    for mask in range(32):
        for name, op in (('max', 'FMNMX.FTZ R12,R8,R9,!PT'), ('sum', 'FADD.FTZ R12,R8,R9')):
            yield Pair(f'{name}-{mask}', op, f'SHFL.BFLY PT,R20,R12,{mask},31', 5)


def program(pairs, pad, base):
    # Establish all memory addresses up front. CTAID appears only in the
    # output stride. The inputs and the expected tile repeat across CTAs.
    code = [
        'S2R R0,SR_TID.X', 'S2R R1,SR_CTAID.X',
        'LDC.64 {R2,R3},#param(src)', 'LDC.64 {R4,R5},#param(dst)',
        f'IMAD R7,R1,{THREADS * len(pairs)},R0',
        'IMAD.WIDE.U32 {R2,R3},R0,16,{R2,R3}',
        'IMAD.WIDE.U32 {R4,R5},R7,8,{R4,R5}',
        'LDG.E.128 {R8,R9,R10,R11},[{R2,R3}]',
        'ISETP.LT.AND P0,PT,R10,RZ,PT', 'ISETP.LT.AND P3,PT,R11,RZ,PT',
        'MOV32I R14,0x1111', 'MOV32I R15,0xffffffff', *['NOP'] * pad,
    ]
    sites = []
    for j, pair in enumerate(pairs):
        # Poison both data and selector destinations so an underscheduled
        # consumer can be told apart from the expected, repeated input.
        cmp = 'EQ' if pad % 2 else 'NE'
        code.extend(['MOV32I R12,0x321', 'MOV32I R13,0x543', 'MOV32I R16,0x987',
                     'MOV32I R20,0x765', 'MOV32I R21,0x456',
                     f'ISETP.{cmp}.AND P1,PT,RZ,RZ,PT', 'NOP'])
        sites.append(len(code))
        code.extend([pair.first, pair.second, 'NOP'])
        if pair.sink:
            code.append(pair.sink)
        code.append(f'STG.E.64 [{{R4,R5}}+{8 * THREADS * j}],{OUTPUT}')
    body = ';\n'.join([*code, 'EXIT']) + ';'
    # Shift only the data registers. Address pairs, RZ and PT remain fixed.
    def relocate(m):
        r = int(m[1])
        return f'R{r + base - 8}' if r >= 8 else m[0]

    body = re.sub(r'\bR(\d+)\b', relocate, body)
    return '#fn pressure(src<8>,dst<8>) {\n' + body + '\n}', sites


def build(pairs, pad, base, profile):
    text, sites = program(pairs, pad, base)
    scheduled = import_sass(text).schedule(latency_profile=profile)
    scheduled.verify_schedule(latency_profile=profile)
    for pair, pc in zip(pairs, sites, strict=True):
        a, b = scheduled.instructions[pc:pc+2]
        if a.controls['stall'] != pair.gap:
            raise ValueError(f'{pair.name} expected W{pair.gap}, got {a.controls}')
        if any(i.controls['req_bits'] or i.controls['batch_t'] for i in (a, b)):
            raise ValueError(f'{pair.name} has an interfering wait or reuse marker')
    return text, sites, scheduled


def image(text, sites, scheduled, stall=None, end_group=None):
    controls = [i.complete_controls() for i in scheduled.instructions]
    for pc in sites:
        if stall is not None:
            controls[pc].stall = stall
        if end_group is not None:
            controls[pc].yield_val = end_group
    stream = iter(_bracket(c) for c in controls)
    explicit = re.sub(';', lambda _: ';' + next(stream), text)
    built = assemble_kernel(explicit, strict_deps=True)
    for pc, ((lo, hi), (base, high)) in enumerate(zip(built.encoded, scheduled.encode(), strict=True)):
        mask = STALL_AND_GROUP if pc in sites else 0
        if lo != base or (hi ^ high) & ~mask:
            raise ValueError(f'i{pc} changed outside the requested fields')
    return built.code


def inputs(seed):
    rng = Random(seed)
    # The same register bits are used as integers, FP32 and packed halves.
    # Keep all input lanes finite under all three interpretations.
    words = array('I')
    for _ in range(THREADS):
        for upper in (0x3f80, 0x4000, 0x4040, 0x4080):
            hi = (rng.getrandbits(1) << 15) | upper | rng.getrandbits(5)
            words.append((hi << 16) | 0x3c00 | rng.getrandbits(10))
    return words.tobytes()


def run(module, grid, data, size):
    src = module.devmem_alloc(len(data))
    dst = module.devmem_alloc(size + 2 * len(GUARD))
    try:
        module.device_write(src, data)
        module.device_write(dst, GUARD + b'\xad' * size + GUARD)
        module.launch('pressure', grid=(grid,), block=(THREADS,), args=[src, dst+len(GUARD)])
        module.synchronize()
        result = module.device_read(dst, size + 2 * len(GUARD))
        if not result.startswith(GUARD) or not result.endswith(GUARD):
            raise AssertionError('output guard overwritten')
        return result[len(GUARD):-len(GUARD)]
    finally:
        module.devmem_free(src)
        module.devmem_free(dst)


def wrong_lanes(actual, expected, pairs):
    if actual == expected:
        return {}
    cols = zip(memoryview(actual).cast('Q'), memoryview(expected).cast('Q'), strict=True)
    return dict(Counter(pairs[(i // THREADS) % len(pairs)].name
                        for i, (a, b) in enumerate(cols) if a != b))


def main():
    parser = ArgumentParser(description=__doc__)
    families = dict(core=core_pairs, math=math_pairs, folded=folded_pairs, exchange=exchange_pairs)
    parser.add_argument('--family', choices=families, default='core')
    parser.add_argument('--seed', type=int, default=317)
    parser.add_argument('--pads', type=int, nargs='+', default=list(range(8)))
    parser.add_argument('--bases', type=int, nargs='+', default=[8, 40])
    parser.add_argument('--grids', type=int, nargs='+', default=[1, 1024])
    parser.add_argument('--static-only', action='store_true')
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    if min(args.pads) < 0 or min(args.grids) < 1:
        parser.error('negative padding or empty grid')
    if any(base % 4 or not 8 <= base <= 232 for base in args.bases):
        parser.error('choose data register bases 8..232 divisible by four')
    pairs = tuple(families[args.family]())
    profiles = PRIMARY
    if args.family != 'core':
        profiles += (MATH,)
    variants = {'reference': (8, 1), 'tuned': (None, None), 'open': (None, 0),
                'end': (None, 1), 'no_producer': (None, None)}
    if args.family == 'math':
        variants['diagnostic_w4'] = (4, 1)
    report = dict(family=args.family, seed=args.seed, threads=THREADS, cases={p.name: p.gap for p in pairs},
                  profiles={p.name: sha256(p.read_bytes()).hexdigest() for p in profiles},
                  versions=variants, records=[])
    sensitive = set()
    failed = set()
    for base in args.bases:
        for pad in args.pads:
            spec = build(pairs, pad, base, profiles)
            data = inputs(args.seed + base + pad)
            expected = {}
            for label, (w, y) in variants.items():
                if label == 'no_producer':
                    # Removing the producer leaves the initialized poison
                    # live. Rebuild the schedule for this separate witness.
                    text, _ = program([replace(p, first='NOP') for p in pairs], pad, base)
                    cubin = image(text, (), import_sass(text).schedule())
                else:
                    cubin = image(*spec, w, y)
                item = dict(base=base, pad=pad, version=label, sha256=sha256(cubin).hexdigest())
                report['records'].append(item)
                if args.static_only:
                    continue
                mod = CudaModule(cubin)
                report['device'] = mod.device_name
                errors = item['wrong_lanes'] = {}
                # One CTA covers every input for the separate witness.
                for grid in ([1] if label == 'no_producer' else sorted(set([1, *args.grids]))):
                    stride = 8 * len(pairs) * THREADS
                    actual = run(mod, grid, data, stride * grid)
                    if label == 'reference' and grid == 1:
                        expected[1] = actual
                    if grid not in expected:
                        expected[grid] = expected[1] * grid
                    bad = wrong_lanes(actual, expected[grid], pairs)
                    errors[grid] = bad
                    if label == 'no_producer':
                        sensitive.update(bad)
                    elif label == 'diagnostic_w4':
                        # Intentionally too short. No operand here reaches an
                        # address, memory descriptor, guard or branch.
                        continue
                    elif bad:
                        print(base, pad, label, grid, bad, flush=True)
                        failed.update(bad)
            print(f'base R{base}, pad {pad} complete', flush=True)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + '\n')
    if failed:
        raise AssertionError(f'unexpected values for {sorted(failed)}')
    if not args.static_only:
        missing = set(report['cases']) - sensitive
        if missing:
            raise AssertionError(f'no positive control observed for {sorted(missing)}')
        print(f'{len(sensitive)} data-sensitive pairs matched the reference')


if __name__ == '__main__':
    main()
