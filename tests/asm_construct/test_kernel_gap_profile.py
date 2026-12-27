"""Check sm_120 fixed RAW edges to branch, memory and shuffle. Add --gpu on GB202."""

from array import array
from collections import Counter
from contextlib import ExitStack, contextmanager
import ctypes as C
import json
from pathlib import Path
import re
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_kernel, import_sass, schedule_sass, verify_sass
from assembler.runner import _check, _cuda
from assembler.sass_schedule import _bracket

GPU = '--gpu' in sys.argv
if GPU:
    sys.argv.remove('--gpu')
PROFILES = ROOT / 'assembler/latencies'
PROFILE = PROFILES / 'sm120.kernel-pairs.json'
TUNED = (PROFILES / 'sm120.raw-gap-rules.json', PROFILES / 'sm120.scalar-pairs.json', PROFILE)
WIDE = 'IMAD.WIDE.U32 {R4,R5},R6,4,{R4,R5}'
LOAD = 'LDG.E R5,desc[{UR0,UR1}][{R4,R5}]'
STORE = 'STG.E desc[{UR0,UR1}][{R4,R5}],R2'
SHFL = 'SHFL.BFLY PT,R3,R2,1,31'
FINISH = ' NOP; #def_label(end) EXIT;'
PAIRS = [
    ('ISETP.LT.U32.AND P0,PT,R3,R4,PT', '@!P0 BRA #label(end)', 13),
    ('ISETP.EQ.AND P6,PT,R3,R4,PT', '@P6 BRA #label(end)', 13),
    (WIDE, LOAD, 6),
    (WIDE, STORE, 6),
    ('FADD R2,R3,R7', STORE, 6),
    ('FFMA R2,R3,R7,0f3d800000', STORE, 6),
    ('IMAD R2,R3,R7,R8', STORE, 6),
    ('IMAD R2,R3,2,R7', SHFL, 5),
    ('LEA R2,R3,R7,1', SHFL, 5),
    ('FADD R2,R3,R7', SHFL, 5),
    ('FADD.FTZ R2,R3,R7', SHFL, 5),
    ('FMNMX.FTZ R2,R3,R7,!PT', SHFL, 5),
]


class RuleTests(unittest.TestCase):
    def test_all_rules(self):
        rules = json.loads(PROFILE.read_text())['rules']
        for (first, second, gap), rule in zip(PAIRS, rules, strict=True):
            with self.subTest(rule=rule['id']):
                source = f'{first}; {second};' + (FINISH if gap == 13 else '')
                raw = import_sass(source)
                self.assertEqual(raw.schedule().instructions[0].controls['stall'], 14 if gap == 13 else 8)
                trial = raw.schedule(latency_profile=PROFILE)
                trial.verify_schedule(latency_profile=PROFILE)
                explicit = schedule_sass(source, latency_profile=PROFILE)
                verify_sass(explicit, latency_profile=PROFILE)
                self.assertEqual(import_sass(explicit).encode(), trial.encode())
                self.assertEqual(trial.instructions[0].controls['stall'], gap)
                with self.assertRaisesRegex(ValueError, 'requires'):
                    trial.verify_schedule()
                controls = [i.complete_controls() for i in trial.instructions]
                controls[0].stall -= 1
                with self.assertRaisesRegex(ValueError, rule['id']):
                    trial._with_controls(controls).verify_schedule(latency_profile=PROFILE)

    def unchanged(self, source):
        with self.subTest(source=source):
            raw = import_sass(source)
            self.assertEqual(raw.schedule().encode(), raw.schedule(latency_profile=PROFILE).encode())

    def test_placement_and_predicates(self):
        for first, second, gap in PAIRS:
            tail = FINISH if gap == 13 else ''
            self.unchanged(f'@P1 {first}; {second};' + tail)
            self.unchanged(f'{first}; NOP; {second};' + tail)
            self.unchanged(f'@P1 BRA #label(join); {first}; #def_label(join) {second};' + (tail or ' EXIT;'))
            if gap != 13:
                self.unchanged(f'{first}; @P1 {second};')

    def test_forms_and_independent_connectors(self):
        for first, second in (
            (WIDE.replace(',4,', ',8,'), LOAD),
            (WIDE.replace('.U32', ''), LOAD),
            (WIDE, LOAD.replace('R5}]', 'R5}+4]')),
            (WIDE, 'LDG.E R2,[{R4,R5}]'),
            (WIDE, 'STG.E.64 desc[{UR0,UR1}][{R4,R5}],{R2,R3}'),
            ('FADD R2,-R3,R7', STORE),
            ('FFMA R2,R3,R7,R8', STORE),
            ('IMAD R2,R3,R7,-R8', STORE),
            ('IMAD R2,R3,3,R7', SHFL),
            ('LEA R2,R3,R7,1', SHFL.replace('BFLY', 'IDX')),
            ('FADD.FTZ R2,-R3,R7', SHFL),
            ('FMNMX.FTZ R2,R3,R7,PT', SHFL),
            ('FMNMX.FTZ R2,R3,R7,!P1', SHFL),
            ('FMNMX.FTZ R2,R3,-R7,!PT', SHFL),
            ('FMNMX R2,R3,R7,!PT', SHFL),
            ('FADD R2,R3,R7', SHFL.replace(',31', ',15')),
            ('S2R R2,SR_CTAID.X', STORE),
            # A data rule cannot relax the address. An address rule cannot relax data.
            ('FADD R4,R3,R7', STORE.replace(',R2', ',R4')),
            (WIDE, STORE.replace(',R2', ',R4')),
        ):
            self.unchanged(f'{first}; {second};')
        for first in ('ISETP.GE.U32.AND P0,PT,R3,R4,PT', 'ISETP.LT.U32.AND P0,PT,R3,R4,!PT'):
            self.unchanged(f'{first}; @P0 BRA #label(end);' + FINISH)

    def test_result_and_late_read_waits(self):
        source = f'{WIDE}; {LOAD.replace("R5,", "R9,")}; FADD R2,R9,R8; {STORE}; MOV R2,RZ;'
        trial = import_sass(source).schedule(latency_profile=PROFILE)
        trial.verify_schedule(latency_profile=PROFILE)
        wide, load, add, store, overwrite = [i.controls for i in trial.instructions]
        self.assertEqual((wide['stall'], add['stall']), (6, 6))
        self.assertIn(load['wr_sb'], add['req_bits'])
        self.assertIn(store['rd_sb'], overwrite['req_bits'])

    def test_negated_data_predicate_needs_explicit_match(self):
        spec = json.loads(PROFILE.read_text())
        rule = next(r for r in spec['rules'] if r['id'] == 'sm120-fmnmx-ftz-to-shfl-bfly')
        operands = rule['producer']['operands']
        raw = import_sass(f'FMNMX.FTZ R2,R3,R7,!PT; {SHFL};')
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'spec.json'
            for explicit, expected in ((True, 5), (False, 8), (None, 8)):
                if explicit is None:
                    operands.pop('Pp')
                else:
                    operands['Pp']['modifiers']['predicate_not'] = explicit
                path.write_text(json.dumps(spec))
                trial = raw.schedule(latency_profile=path)
                self.assertEqual(trial.instructions[0].controls['stall'], expected)

    def test_profile_validation(self):
        spec = json.loads(PROFILE.read_text())
        rule = spec['rules'][2]
        invalid = (
            dict(when=dict(rule['when'], consumer_kind='any')),
            dict(when=dict(rule['when'], placement='any')),
            dict(when=dict(rule['when'], both_unpredicated=False)),
            dict(producer={}),
            dict(producer=rule['consumer']),
            dict(consumer=rule['producer']),
            dict(consumer=dict(rule['consumer'], access={'slot': 'Ra'})),
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'profile.json'
            for edit in invalid:
                with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, 'RAW gap profile'):
                    path.write_text(json.dumps(dict(spec, rules=[dict(rule, **edit)])))
                    import_sass('NOP;').schedule(latency_profile=path)


PITCH, GRID = 128, 7
COUNT = PITCH * GRID
POISON = 0xadadadad
MASK = 0xffffffff
PADS = (0, 1, 3, 6)


@contextmanager
def mapped_pages():
    """Distinct device pages exactly 4 GiB apart, backed by only two allocations.

    Both old and new low/high words form valid in-bounds pointers. If either
    half is stale the input or output pattern identifies the wrong access.
    """
    from probe_icache_alias import CUmemAccessDesc, CUmemLocation, Vmm
    api = _cuda()
    with ExitStack() as stack:
        mapping = Vmm(same_physical=False)
        stack.callback(mapping.close)
        size = mapping.size
        span = (1 << 32) + size
        base = C.c_ulonglong()
        _check(api.cuMemAddressReserve(C.byref(base), span, 0, 0, 0))
        stack.callback(lambda: _check(api.cuMemAddressFree(base.value, span)))
        access = CUmemAccessDesc(CUmemLocation(1, 0), 3)
        for i, handle in enumerate(mapping.handles):
            ptr = base.value + (i << 32)
            _check(api.cuMemMap(ptr, size, 0, handle, 0))
            stack.callback(lambda ptr=ptr: _check(api.cuMemUnmap(ptr, size)))
            _check(api.cuMemSetAccess(ptr, size, C.byref(access), 1))
        yield base.value


@unittest.skipUnless(GPU, 'pass --gpu on an sm_120 device')
class DeviceTests(unittest.TestCase):
    def module(self, source, pad, probes, *, retime=False):
        options = (dict(latency_profile=TUNED, reuse='balanced', cfg_scoreboards='grouped')
                   if pad & 1 else dict(latency_profile=PROFILE))
        fn = import_sass(source).schedule(**options)
        if retime:
            fn = fn.randomize_schedule(seed=241+pad, stalls=False, latency_profile=options['latency_profile'])
        fn.verify_schedule(latency_profile=options['latency_profile'])
        # Check the encoded pair really exercises the shorter stall without
        # a scoreboard wait on its consumer hiding a stale register.
        tested = Counter()
        for before, after in zip(fn.instructions, fn.instructions[1:]):
            pair = (before.mnemonic, after.mnemonic)
            if pair not in probes:
                continue
            gap = {'BRA': 13, 'SHFL': 5}.get(after.mnemonic, 6)
            self.assertEqual(before.controls['stall'], gap)
            self.assertFalse(after.controls['req_bits'], (after.id, after.controls))
            tested[pair] += 1
        self.assertEqual(tested, probes)
        controls = iter(_bracket(i.complete_controls()) for i in fn.instructions)
        explicit = re.sub(';', lambda _: ';' + next(controls), source)
        image = assemble_kernel(explicit, strict_deps=True)
        self.assertEqual(image.encoded, fn.encode())
        return CudaModule(image.code)

    def check_words(self, observed, expected):
        if observed != expected.tobytes():
            words = memoryview(observed).cast('I')
            index = next(i for i, x in enumerate(words) if x != expected[i])
            self.fail(f'word {index}, got {words[index]:#x}, expected {expected[index]:#x}')

    def check_output(self, module, block, values, *args, grid=GRID):
        expected = array('I', [POISON] * 16)
        expected.extend(x if i % PITCH < block else POISON for i, x in enumerate(values))
        expected.extend([POISON] * 16)
        size = 4 * len(expected)
        base = module.devmem_alloc(size)
        try:
            module.device_write(base, b'\xad' * size)
            module.launch('probe', grid=(grid,), block=(block,), args=[base + 64, *args])
            module.synchronize()
            self.check_words(module.device_read(base, size), expected)
        finally:
            module.devmem_free(base)

    def test_branch_guard(self):
        # Leave the opposite predicate in the same physical slot. A stale
        # read on either polarity changes the marker in every affected lane.
        for pad, pred in zip(PADS, ('P0', 'P1', 'P3', 'P6'), strict=True):
            for cmp, opposite in (('LT.U32', 'GE.U32'), ('EQ', 'NE')):
                for invert in (True, False):
                    text = f"""#fn probe(out<8>,k<4>) {{
                        S2R R0,SR_TID.X; S2R R2,SR_CTAID.X;
                        LDC R1,#param(k); LDC.64 {{R4,R5}},#param(out);
                        IMAD R3,R2,{PITCH},R0;
                        IMAD.WIDE.U32 {{R4,R5}},R3,4,{{R4,R5}};
                        MOV32I R8,0x12345678;
                        ISETP.{opposite}.AND {pred},PT,R0,R1,PT;
                        @{pred} MOV32I R8,0xfeedc0de;
                        {'NOP; ' * pad}
                        ISETP.{cmp}.AND {pred},PT,R0,R1,PT;
                        @{'!' if invert else ''}{pred} BRA #label(skip);
                        MOV32I R8,0x87654321;
                        #def_label(skip) STG.E [{{R4,R5}}],R8;
                        EXIT;
                    }}"""
                    module = self.module(text, pad, {('ISETP', 'BRA'): 1})
                    for block in (17, 32, 67, 128):
                        for limit in (0, 1, 16, 31, 32, 65, 127, MASK):
                            with self.subTest(pred=pred, cmp=cmp, invert=invert, block=block, limit=limit):
                                row = []
                                for i in range(PITCH):
                                    active = i < limit if cmp == 'LT.U32' else i == limit
                                    marker = 0x12345678 if active else 0xfeedc0de
                                    row.append(marker if active != invert else 0x87654321)
                                self.check_output(module, block, row * GRID, limit)

    def test_address_words(self):
        # In-place and out-of-place WIDE addresses, load destination aliasing
        # the low or high source word or neither. Page 0 is always a live
        # alternative for old addresses, page 1 requires a fresh upper word.
        plane = 0x4000 // 4
        with mapped_pages() as base:
            self.assertLess((base & MASK) + 4 * plane * 4, 1 << 32)
            for pad, (src, dst, result) in zip(PADS, ((4, 6, 4), (4, 6, 5), (10, 12, 9), (10, 12, 10)), strict=True):
                a, b = f'{{R{src},R{src+1}}}', f'{{R{dst},R{dst+1}}}'
                text = f"""#fn probe(src<8>,dst<8>,add<4>) {{
                    S2R R0,SR_TID.X; S2R R1,SR_CTAID.X; LDC R2,#param(add);
                    LDC.64 {{R4,R5}},#param(src); LDC.64 {{R6,R7}},#param(dst);
                    LDC.64 {{R10,R11}},#param(src); LDC.64 {{R12,R13}},#param(dst);
                    LDCU.64 {{UR0,UR1}},#spec_const(SLOT_DEFAULT_CDESC);
                    MOV R20,UR0; MOV R21,UR1;
                    IMAD R8,R1,{PITCH},R0; IADD R8,R2,R8;
                    {'NOP; ' * pad}
                    IMAD.WIDE.U32 {b},R8,4,{{R6,R7}};
                    STG.E desc[{{UR0,UR1}}][{b}],R8;
                    IMAD.WIDE.U32 {a},R8,4,{{R4,R5}};
                    LDG.E R{result},desc[{{UR0,UR1}}][{a}];
                    STG.E desc[{{UR0,UR1}}][{b}+0x4000],R{result};
                    EXIT;
                }}"""
                module = self.module(text, pad, {('IMAD', 'STG'): 1, ('IMAD', 'LDG'): 1})
                for block in (17, 32, 67, 128):
                    for high in (0, 1):
                        with self.subTest(pad=pad, block=block, high=high):
                            pages = [array('I', [POISON] * (3 * plane + 32)) for _ in range(2)]
                            for j, page in enumerate(pages):
                                for i in range(COUNT):
                                    page[16+i] = (0x12345678 + 0x11111111*j + i*1664525) & MASK
                                module.device_write(base + (j << 32), page.tobytes())
                            page = pages[high]
                            offset = high << 30
                            for i in range(COUNT):
                                if i % PITCH < block:
                                    page[16+plane+i] = i + offset
                                    page[16+2*plane+i] = page[16+i]
                            module.launch('probe', grid=(GRID,), block=(block,),
                                          args=[base+64, base+64+4*plane, offset])
                            module.synchronize()
                            for j, page in enumerate(pages):
                                self.check_words(module.device_read(base + (j << 32), 4*len(page)), page)

    def test_store_data(self):
        def fbits(value):
            return struct.unpack('<I', struct.pack('<f', value))[0]

        # Disjoint destination, then in-place overwrites of Ra, Rb or Rc.
        layouts = [(8, 9, 10, 12), (9, 8, 10, 9), (8, 10, 12, 10), (9, 11, 13, 13)]
        for pad, (a, b, c, d), add in zip(PADS, layouts, (0.0625, 1.0, -1.0, 0.0), strict=True):
            for instruction in ('FADD', 'FFMA', 'IMAD'):
                if instruction == 'IMAD':
                    x, y, z = 0x12345678, 1664525, 1013904223
                    tail = f',R{c}'
                    expected = [((x+i)*y + z) & MASK for i in range(COUNT)]
                else:
                    x, y, z = fbits(1.0), fbits(2.0), 0x22334455
                    xs = [1.0 + i * 2**-23 for i in range(COUNT)]
                    tail = '' if instruction == 'FADD' else f',0f{fbits(add):08x}'
                    expected = [fbits(v + 2.0 if instruction == 'FADD' else v*2.0 + add) for v in xs]
                text = f"""#fn probe(out<8>) {{
                    S2R R0,SR_TID.X; S2R R1,SR_CTAID.X;
                    LDC.64 {{R4,R5}},#param(out);
                    LDCU.64 {{UR0,UR1}},#spec_const(SLOT_DEFAULT_CDESC);
                    IMAD R3,R1,{PITCH},R0;
                    IMAD.WIDE.U32 {{R4,R5}},R3,4,{{R4,R5}};
                    MOV R20,UR0; MOV R21,UR1;
                    MOV32I R{d},0xdeadbeef;
                    MOV32I R{a},{x}; MOV32I R{b},{y}; MOV32I R{c},{z};
                    {'NOP; ' * pad} IADD R{a},R{a},R3;
                    {instruction} R{d},R{a},R{b}{tail};
                    STG.E desc[{{UR0,UR1}}][{{R4,R5}}],R{d};
                    EXIT;
                }}"""
                with self.subTest(instruction=instruction, pad=pad):
                    module = self.module(text, pad, {(instruction, 'STG'): 1})
                    for block in (17, 32, 67, 128):
                        self.check_output(module, block, expected)

    def test_shuffle(self):
        for pad, (a, d) in zip(PADS, ((8, 8), (9, 9), (8, 9), (9, 8)), strict=True):
            lines = [
                '#fn probe(out<8>) {', 'S2R R0,SR_TID.X;', 'S2R R1,SR_CTAID.X;',
                'LDC.64 {R4,R5},#param(out);', f'IMAD R3,R1,{PITCH},R0;',
                'IMAD.WIDE.U32 {R4,R5},R3,4,{R4,R5};',
                f'MOV R{a},R3;', 'MOV32I R10,0x12345678;', 'NOP; ' * pad,
            ]
            values = list(range(COUNT))
            expected = []
            for step, mask in enumerate((1, 2, 4, 8, 16, 31) * 2):
                lines.extend([
                    f'IMAD R{d},R{a},2,R10;' if step % 2 == 0 else f'LEA R{d},R{a},R10,1;',
                    f'SHFL.BFLY PT,R{a},R{d},{mask},31;',
                    # Preserve every intermediate without a pending STG
                    # read of the next SHFL destination.
                    f'MOV R{24+step},R{a};',
                    f'STG.E [{{R4,R5}}+{4*COUNT*step}],R{24+step};',
                ])
                values = [(2*values[i ^ mask] + 0x12345678) & MASK for i in range(COUNT)]
                expected.extend(values)
            text = '\n'.join([*lines, 'EXIT;', '}'])
            with self.subTest(pad=pad):
                module = self.module(text, pad, {('IMAD', 'SHFL'): 6, ('LEA', 'SHFL'): 6})
                for block in (32, 96, 128):
                    self.check_output(module, block, expected)

    def test_fadd_shuffle_chain(self):
        for pad, (a, d) in zip(PADS, ((8, 8), (9, 9), (8, 9), (9, 8)), strict=True):
            lines = [
                '#fn probe(out<8>) {', 'S2R R0,SR_TID.X;', 'S2R R1,SR_CTAID.X;',
                'LDC.64 {R4,R5},#param(out);', f'IMAD R3,R1,{PITCH},R0;',
                'IMAD.WIDE.U32 {R4,R5},R3,4,{R4,R5};',
                'MOV32I R11,0x3f800000;', f'IMAD R{a},R3,0x2000,R11;', 'NOP; ' * pad,
            ]
            # Input 1 + i/1024 keeps every partial sum exactly representable.
            values = [1.0 + i / 1024 for i in range(COUNT)]
            masks = (1, 2, 4, 8, 16) * 8
            for mask in masks:
                lines.extend((f'SHFL.BFLY PT,R10,R{a},{mask},31;', f'FADD R{d},R{a},R10;'))
                values = [v + values[i ^ mask] for i, v in enumerate(values)]
                a, d = d, a
            text = '\n'.join([*lines, f'STG.E [{{R4,R5}}],R{a};', 'EXIT;', '}'])
            expected = struct.unpack(f'<{COUNT}I', struct.pack(f'<{COUNT}f', *values))
            with self.subTest(pad=pad):
                module = self.module(text, pad, {('FADD', 'SHFL'): len(masks)-1})
                for block in (32, 96, 128):
                    self.check_output(module, block, expected)

    def test_all_shuffle_masks(self):
        # Keep the addend lane-specific after every exchange. Save every
        # step so later operations cannot conceal an early stale value.
        grid = 192
        count = PITCH * grid
        for op in ('IMAD', 'LEA', 'FADD', 'FADD.FTZ', 'FMNMX.FTZ'):
            floating = op.startswith('F')
            for pad, (a, d) in zip(PADS, ((8, 8), (9, 9), (8, 9), (9, 8)), strict=True):
                lines = [
                    '#fn probe(out<8>) {', 'S2R R0,SR_TID.X;', 'S2R R1,SR_CTAID.X;',
                    'LDC.64 {R4,R5},#param(out);', f'IMAD R3,R1,{PITCH},R0;',
                    'IMAD.WIDE.U32 {R4,R5},R3,4,{R4,R5};',
                ]
                if floating:
                    # Units of 2^-16 keep every partial sum exact over 192 CTAs.
                    lines += ['MOV32I R14,0x3f800000;', f'IMAD R{a},R3,0x80,R14;',
                              'IMAD R11,R3,0x100,R14;']
                    values = [65536+i for i in range(count)]
                    add = [65536+2*i for i in range(count)]
                else:
                    lines += [f'MOV R{a},R3;', 'MOV32I R14,0x1234;', 'IADD R11,PT,R3,R14;']
                    values = list(range(count))
                    add = [0x1234+i for i in range(count)]
                lines.extend(['NOP;']*pad)
                expected = []
                for step in range(32):
                    mask = (7*step+pad) % 32
                    lines += [
                        {'IMAD': f'IMAD R{d},R{a},2,R11;', 'LEA': f'LEA R{d},R{a},R11,1;',
                         'FADD': f'FADD R{d},R{a},R11;', 'FADD.FTZ': f'FADD.FTZ R{d},R{a},R11;',
                         'FMNMX.FTZ': f'FMNMX.FTZ R{d},R{a},R11,!PT;'}[op],
                        f'SHFL.BFLY PT,R{a},R{d},{mask},31;',
                        f'MOV R{24+step},R{a};',
                        f'STG.E [{{R4,R5}}+{4*count*step}],R{24+step};',
                    ]
                    if op == 'FMNMX.FTZ':
                        values = [max(values[i ^ mask], add[i ^ mask]) for i in range(count)]
                    else:
                        scale = 1 if floating else 2
                        values = [(scale*values[i ^ mask] + add[i ^ mask]) & MASK for i in range(count)]
                    expected.extend(values)
                if floating:
                    expected = memoryview(array('f', (x / 65536 for x in expected))).cast('B').cast('I')
                with self.subTest(pad=pad, op=op):
                    module = self.module('\n'.join([*lines, 'EXIT;', '}']), pad, {(op.split('.')[0], 'SHFL'): 32},
                                         retime=pad >= 3)
                    for block in (32, 96, 128):
                        self.check_output(module, block, expected, grid=grid)


if __name__ == '__main__':
    if GPU:
        from probe_icache_alias import ensure_v4_context
        ensure_v4_context()
    unittest.main()
