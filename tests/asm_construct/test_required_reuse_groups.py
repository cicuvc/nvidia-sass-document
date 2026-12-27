"""Required operand reuse must survive synthesis and timing randomization."""
from pathlib import Path
import re
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, ReuseConstraintError, assemble_kernel, import_sass
from assembler.sass_schedule import _bracket


GPU = '--gpu' in sys.argv
if GPU:
    sys.argv.remove('--gpu')
FIRST = 'FFMA R6,R0,R1,R2;'
MIDDLE = 'IADD R3,PT,R5,R4;'
LAST = 'FFMA R7,R0,R1,R3;'
EXAMPLE = f'{FIRST} {MIDDLE} {LAST} EXIT;'
PRED = 'LOP3.LUT P5,RZ,R55,0x20,RZ,0xc0,!PT;'
READ = 'P2R R75,PR,RZ,0x20;'


class RequiredGroups(unittest.TestCase):
    def check_mark(self, fn, start, slot, end):
        fn.verify_schedule()
        marks = fn.plan_reuse(add=False).required
        self.assertIn((start, slot, end), [(m.producer, m.slot, m.consumer) for m in marks])
        self.assertIn(slot, fn.instructions[start].reuse_slots)
        for inst in fn.instructions[start:end]:
            self.assertEqual(inst.controls['yield_val'], 0)
            self.assertLessEqual(inst.controls['stall'], 11)

    def test_intervening_dependency(self):
        plain = import_sass(EXAMPLE).schedule()
        self.assertEqual(plain.instructions[1].controls['yield_val'], 1)
        fn = import_sass(EXAMPLE, required_reuse={0: 'Ra'})
        for policy in (False, True, 'balanced'):
            with self.subTest(policy=policy):
                trial = fn.schedule(reuse=policy)
                self.check_mark(trial, 0, 'Ra', 2)
                self.assertEqual(trial.instructions[1].controls['stall'], 6)
                for seed in range(8):
                    self.check_mark(trial.randomize_schedule(seed=seed), 0, 'Ra', 2)

    def test_overlapping_intervals_end_at_the_collector_read(self):
        source = """
            FFMA R10,R0,R1,R2;
            FFMA R11,R3,R4,R5;
            FFMA R12,R0,R7,R5;
            FFMA R13,R3,R4,R12;
            FADD R14,R13,R15;
            EXIT;
        """
        fn = import_sass(source, required_reuse={0: 'Ra', 1: 'Rb'}).schedule()
        self.check_mark(fn, 0, 'Ra', 2)
        self.check_mark(fn, 1, 'Rb', 3)
        self.assertEqual(fn.instructions[3].controls['yield_val'], 1)

    def test_repair_long_gap_within_one_group(self):
        source = f'{FIRST} {PRED} NOP; {READ} {LAST} EXIT;'
        fn = import_sass(source, required_reuse={0: 'Ra'}).schedule()
        self.check_mark(fn, 0, 'Ra', 4)
        self.assertEqual(sum(i.controls['stall'] for i in fn.instructions[1:3]), 13)
        for seed in range(32):
            self.check_mark(fn.randomize_schedule(seed=seed), 0, 'Ra', 4)

    def test_unavoidable_boundaries(self):
        for middle, reason in (('ERRBAR;', 'fixed-yield'), (PRED + READ, 'stall-range')):
            fn = import_sass(f'{FIRST} {middle} {LAST} EXIT;', required_reuse={0: 'Ra'})
            with self.subTest(middle=middle):
                with self.assertRaises(ReuseConstraintError) as cm:
                    fn.schedule()
                error = cm.exception
                self.assertEqual((error.producer, error.slot, error.code), (0, 'Ra', reason))

    def test_verify_observed_controls(self):
        fn = import_sass(EXAMPLE, required_reuse={0: 'Ra'}).schedule()
        for pc, key, value, code in ((0, 'batch_t', 0, 'missing-mark'), (1, 'yield_val', 1, 'end-group')):
            controls = [inst.complete_controls() for inst in fn.instructions]
            setattr(controls[pc], key, value)
            with self.subTest(key=key), self.assertRaisesRegex(ReuseConstraintError, code):
                fn._with_controls(controls).verify_schedule()

    @unittest.skipUnless(GPU, 'pass --gpu on an sm_120 device')
    def test_warp_outputs(self):
        source = f"""#fn pairs(dst<8>) {{
            S2R R8,SR_TID.X; LDC.64 {{R10,R11}},#param(dst);
            IMAD.WIDE.U32 {{R10,R11}},R8,8,{{R10,R11}};
            MOV32I R0,0x3f800000; MOV32I R1,0x40000000;
            MOV32I R2,0x3f000000; MOV32I R4,0x40400000;
            MOV R5,R8; IADD R0,R0,R8;
            #def_label(site) {FIRST} {MIDDLE} {LAST}
            STG.E.64 [{{R10,R11}}],{{R6,R7}}; EXIT;
        }}"""
        raw = import_sass(source, required_reuse={'site': 'Ra'})
        site = raw.labels['site']
        expected = b''.join(struct.pack('<ff', 2.5 + i*2**-22, 5.0 + i*2**-21) for i in range(128))
        for mode in (False, 'balanced'):
            trial = raw.schedule(reuse=mode)
            for fn in (trial, trial.randomize_schedule(seed=171)):
                self.check_mark(fn, site, 'Ra', site + 2)
                controls = iter(_bracket(i.complete_controls()) for i in fn.instructions)
                text = re.sub(';', lambda _: ';' + next(controls), source)
                image = assemble_kernel(text, strict_deps=True)
                self.assertEqual(image.encoded, fn.encode())
                module = CudaModule(image.code)
                ptr = module.devmem_alloc(len(expected))
                try:
                    module.device_write(ptr, b'\xad' * len(expected))
                    module.launch('pairs', grid=(1,), block=(128,), args=[ptr])
                    module.synchronize()
                    self.assertEqual(module.device_read(ptr, len(expected)), expected)
                finally:
                    module.devmem_free(ptr)


if __name__ == '__main__':
    unittest.main()
