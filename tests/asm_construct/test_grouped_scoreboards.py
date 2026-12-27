"""sm120 opt-in claim grouping, UPq loop credit bounds and a device oracle."""

from pathlib import Path
import random
import re
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, ScoreboardStream, assemble_kernel, import_sass
from assembler.cfg_scoreboards import _histories
from assembler.sass_cfg import machine_control_flow
from assembler.sass_schedule import _bracket


GROUPED = dict(cfg_scoreboards='grouped')
POOL = (2, 5)
GPU = '--gpu' in sys.argv
if GPU:
    sys.argv.remove('--gpu')


def remove_wait(f, pc, sb):
    controls = [i.complete_controls() for i in f.instructions]
    controls[pc].req_bits = controls[pc].req_bits - {sb}
    return f._with_controls(controls)


def burst(n, *, late=False, loop=False):
    """Every load has a different consumer. Optional overwrite of the base pair."""
    body = [f'LDG.E R{8+i},[{{R2,R3}}+{4*i}];' for i in range(n)]
    if late:
        body.append('MOV R2,R0;')
    body.extend(f'MOV R120,R{8+i};' for i in range(n))
    if loop:
        body = ['#def_label(top)', *body, 'BRA.U UP0,#label(top);']
    return import_sass('\n'.join([*body, 'EXIT;']))


class GroupedTests(unittest.TestCase):
    def test_reserve_last_counter_for_late_read(self):
        f = import_sass('LDG.E R8,[{R2,R3}]; LDG.E R9,[{R2,R3}+4]; '
                        'LDG.E R10,[{R4,R5}]; MOV R4,R0; MOV R12,R8; '
                        'MOV R13,R9; MOV R14,R10; EXIT;')
        g = f.schedule(**GROUPED, scoreboard_pool=POOL)
        cs = [i.complete_controls() for i in g.instructions]
        self.assertEqual([(c.wr_sb, c.rd_sb) for c in cs[:3]], [(2, 7), (2, 7), (2, 5)])
        self.assertEqual([c.req_bits for c in cs[:5]], [set(), set(), set(), {5}, {2}])
        g.verify_schedule()

    def test_two_distinct_counters(self):
        for loop in (False, True):
            with self.subTest(loop=loop):
                f = burst(16, late=True, loop=loop)
                baseline = f.schedule(scoreboard_pool=POOL)
                g = f.schedule(**GROUPED, scoreboard_pool=POOL)
                g.verify_schedule()
                cs = [i.complete_controls() for i in g.instructions]
                self.assertEqual({(c.wr_sb, c.rd_sb) for c in cs[:16]}, {POOL})
                self.assertFalse(any(c.req_bits for c in cs[:16]))
                self.assertEqual(cs[16].req_bits, {5})  # release address
                self.assertEqual(cs[17].req_bits, {2})  # first numerical consumer
                self.assertFalse(any(c.req_bits for c in cs[18:]))
                with self.assertRaisesRegex(ValueError, 'missing req|capacity exceeded'):
                    remove_wait(g, 16, 5).verify_schedule()
                with self.assertRaisesRegex(ValueError, 'missing req|capacity exceeded'):
                    remove_wait(g, 17, 2).verify_schedule()
                self.assertEqual(f.schedule(scoreboard_pool=POOL).encode(), baseline.encode())
                self.assertTrue(any(i.controls['req_bits'] for i in baseline.instructions[:16]))
                self.assertTrue(all(not i.controls for i in f.instructions))

    def test_history_bounds(self):
        for branch, bound in [
            ('BRA.U UP0,', 1), ('BRA.U !UP0,', 1), ('BRA.U.ALL UP1,', 1),
            ('@P0 BRA.U UP0,', 32), ('@!PT BRA.U !UP2,', 32),
            ('BRA.U P2, UP0,', 32), ('BRA.U.ANY UP0,', 32), ('@P3 BRA', 32),
        ]:
            with self.subTest(branch=branch):
                f = import_sass(f'#def_label(top) {branch} #label(top); EXIT;')
                cfg = machine_control_flow(f, 'require')
                self.assertEqual(_histories(f, cfg), 32)
                self.assertEqual(_histories(f, cfg, uniform_up=True), bound)

    def test_full_counter_still_drains(self):
        for loop in (False, True):
            f = burst(64, loop=loop)
            g = f.schedule(**GROUPED, scoreboard_pool=(3,))
            g.verify_schedule()
            waits = [i.id for i in g.instructions if i.controls['req_bits']]
            self.assertEqual(waits, [63, 64 if loop else 127])
            with self.assertRaisesRegex(ValueError, 'capacity exceeded'):
                remove_wait(g, 63, 3).verify_schedule()
            if loop:
                with self.assertRaisesRegex(ValueError, 'capacity exceeded'):
                    g.verify_schedule(cfg_scoreboards='bounded')

    def test_guarded_claim_does_not_merge(self):
        f = import_sass('@P0 LDG.E R8,[{R2,R3}]; LDG.E R9,[{R2,R3}+4]; '
                        'IADD R10,PT,R8,R9; EXIT;')
        g = f.schedule(**GROUPED, scoreboard_pool=(5,))
        self.assertEqual(g.instructions[1].controls['req_bits'], {5})
        self.assertEqual(g.instructions[2].controls['req_bits'], {5})
        g.verify_schedule()

    def test_protocol_counter_preserved(self):
        copies = ScoreboardStream('copies', claims=((0, 'wr_sb'),), waits=(1,))
        f = import_sass('LDGDEPBAR; DEPBAR.LE SB2,1; LDG.E R8,[{R2,R3}]; '
                        'LDG.E R9,[{R2,R3}+4]; MOV R10,R8; MOV R11,R9;',
                        scoreboard_streams=(copies,))
        base = f.schedule(cfg_scoreboards='bounded')
        g = f.schedule(**GROUPED)
        self.assertEqual(g.encode(), base.encode())
        g.verify_schedule()

    def test_unchanged_with_explicit_completion(self):
        f = import_sass('FENCE.VIEW.ASYNC.S; SYNCS.EXCH.64 URZ,[UR9],UR4; MEMBAR.ALL.CTA;',
                        completion_waits={1: ((0, 'wr_sb'),), 2: ((1, 'wr_sb'),)})
        g = f.schedule(**GROUPED)
        self.assertEqual(g.encode(), f.schedule(cfg_scoreboards='bounded').encode())
        g.verify_schedule()

    def test_seeded_sampling(self):
        f = burst(16, late=True, loop=True)
        for seed in range(8):
            opts = dict(**GROUPED, scoreboard_pool=POOL, scoreboard_seed=seed)
            g = f.schedule(**opts)
            g.verify_schedule()
            g.randomize_schedule(seed=seed).verify_schedule()
            self.assertEqual(g.encode(), f.schedule(**opts).encode())


ROWS, STRIDE = 16, 128


def kernel():
    loads = [f'LDG.E R{i+8},[{{R2,R3}}+{4*i*STRIDE}];' for i in range(ROWS)]
    adds = [f'IADD3 R6,PT,PT,R6,R{i+8},R{i+9};' for i in range(0, ROWS, 2)]
    return '\n'.join([
        '#fn grouped(src<8>,dst<8>,n<4>) {',
        'S2R R0,SR_TID.X;',
        'LDC.64 {R2,R3},#param(src);',
        'LDC.64 {R4,R5},#param(dst);',
        'LDCU UR6,#param(n);',
        'IMAD.WIDE.U32 {R2,R3},R0,4,{R2,R3};',
        'IMAD.WIDE.U32 {R4,R5},R0,4,{R4,R5};',
        'MOV R6,RZ;',
        f'MOV R7,{ROWS * STRIDE};',
        'UISETP.EQ.AND UP0,UPT,UR6,URZ,UPT;',
        'BRA.U UP0,#label(done);',
        '#def_label(loop)', *loads,
        'IMAD.WIDE.U32 {R2,R3},R7,4,{R2,R3};', *adds,
        'UIADD3 UR6,UPT,UPT,UR6,-1,URZ;',
        'UISETP.EQ.AND UP0,UPT,UR6,URZ,UPT;',
        'BRA.U !UP0,#label(loop);',
        '#def_label(done)',
        'STG.E [{R4,R5}],R6;',
        'EXIT;', '}',
    ])


def grouped_kernel(source):
    trial = import_sass(source).schedule(**GROUPED, scoreboard_pool=POOL)
    trial.verify_schedule()
    controls = iter(_bracket(i.complete_controls()) for i in trial.instructions)
    explicit = re.sub(';', lambda _: ';' + next(controls), source)
    # The Machine IR verifier has already checked the grouped counter policy.
    result = assemble_kernel(explicit, strict_deps=True)
    if result.encoded != trial.encode():
        raise AssertionError('reassembled controls differ')
    return trial, result.code


class DeviceTests(unittest.TestCase):
    def test_device_fixture(self):
        trial, _ = grouped_kernel(kernel())
        loads = [i.complete_controls() for i in trial.instructions if i.mnemonic == 'LDG']
        self.assertEqual(len(loads), ROWS)
        self.assertEqual(len({(i.wr_sb, i.rd_sb) for i in loads}), 1)
        self.assertFalse(any(i.req_bits for i in loads[1:]))

    @unittest.skipUnless(GPU, 'pass --gpu on an sm_120 device')
    def test_uniform_loops(self):
        _, code = grouped_kernel(kernel())
        mod = CudaModule(code)
        rng = random.Random(8317)
        poison = 0xadadadad
        src = mod.devmem_alloc(4 * ROWS * STRIDE * 17)
        dst = mod.devmem_alloc(4 * STRIDE)
        try:
            for rounds in (0, 1, 2, 7, 17):
                values = [rng.getrandbits(32) for _ in range(ROWS * STRIDE * max(1, rounds))]
                mod.device_write(src, struct.pack(f'<{len(values)}I', *values))
                sums = [sum(values[i:rounds*ROWS*STRIDE:STRIDE]) & 0xffffffff for i in range(STRIDE)]
                for block in (17, 32, 65, STRIDE):
                    mod.device_write(dst, b'\xad' * (4 * STRIDE))
                    mod.launch('grouped', grid=(1,), block=(block,), args=[src, dst, rounds])
                    mod.synchronize()
                    got = struct.unpack(f'<{STRIDE}I', mod.device_read(dst, 4 * STRIDE))
                    self.assertEqual(list(got), sums[:block] + [poison]*(STRIDE-block))
        finally:
            mod.devmem_free(src)
            mod.devmem_free(dst)


if __name__ == '__main__':
    unittest.main()
