"""Word-level latency overrides through scheduling, encoded controls and verification."""
import json
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_flat, assemble_kernel, parse_sass, schedule_sass, verify_sass

PROFILE = ROOT / 'assembler/latencies/sm120.raw-gap-rules.json'
WIDE = 'IMAD.WIDE.U32 {R10,R11},R2,R3,{R8,R9}'
PRODUCERS = [
    ('IMAD R9,R4,R5,R6', 2, 4),
    ('FFMA R9,R4,R5,R6', 2, 4),
    ('IADD R9,R4,R5', 3, 5),
    ('LOP3.LUT R9,R4,R5,R6,0x96,!PT', 3, 5),
]


def controls(source, profile=PROFILE):
    text = schedule_sass(source, latency_profile=profile)
    verify_sass(text, latency_profile=profile)
    return [i.sched for i in parse_sass(text)]


def reject(call, detail):
    try:
        call()
    except ValueError as exc:
        assert detail in str(exc), str(exc)
    else:
        raise AssertionError(f'expected error containing {detail}')


def static_cases():
    for producer, hi, normal in PRODUCERS:
        for rd, ra, expected in [('R9', 'R2', hi), ('R8', 'R2', normal),
                                 ('R9', 'R9', normal), ('R8', 'R8', normal)]:
            src = producer.replace('R9', rd) + '; ' + WIDE.replace('R2,', ra + ',') + ';'
            assert controls(src)[0].stall == expected, src
            assert assemble_flat(src, auto_schedule=True, latency_profile=PROFILE) == assemble_flat(
                schedule_sass(src, latency_profile=PROFILE))
    p = PRODUCERS[0][0]
    pair = p + '; ' + WIDE + ';'
    assert controls(pair, None)[0].stall == 6
    assert controls('@P0 ' + pair)[0].stall == 6
    assert controls(pair.replace('R4,R5,R6', 'R4,R5,-R6'))[0].stall == 6
    assert controls(pair.replace('.U32', ''))[0].stall == 6
    assert sum(c.stall for c in controls(pair.replace('; ', '; NOP; '))[:2]) == 6
    reject(lambda: verify_sass(schedule_sass(pair, latency_profile=PROFILE)), 'requires 6 cycles')
    reject(lambda: verify_sass(schedule_sass(pair, latency_profile=PROFILE).replace(':2:0]', ':1:0]', 1), latency_profile=PROFILE), 'fma_result-to-wide-rc1')

    # The consumer is a join. Its physically preceding producer is in another block.
    across = '@P0 BRA #label(join); ' + p + '; #def_label(join) ' + WIDE + '; EXIT;'
    text = schedule_sass(across, latency_profile=PROFILE)
    verify_sass(text, latency_profile=PROFILE)
    assert p + ';[7:7:{}:6:1]' in text
    # Within a block of a nonlinear CFG the same pair may still use the exception.
    within = '@P0 BRA #label(done); ' + pair + ' #def_label(done) EXIT;'
    text = schedule_sass(within, latency_profile=PROFILE)
    verify_sass(text, latency_profile=PROFILE)
    assert p + ';[7:7:{}:2:0]' in text

    wide_mul = 'IMAD.WIDE.U32 {R24,R25},R27,R8,RZ; '
    for rb, expected in [('-R24', 3), ('-R25', 5), ('R24', 5)]:
        assert controls(wide_mul + f'IADD R31,P0,RZ,{rb};')[0].stall == expected
    lop = 'LOP3.LUT R9,R4,R5,R6,0x96,!PT; '
    assert controls(lop + 'LOP3.LUT R1,R9,R2,R3,0x96,!PT;')[0].stall == 4
    assert controls(lop + 'IMAD R1,R2,R9,R3;')[0].stall == 5
    assert controls('HFMA2 R9,R4,R5,R6; HFMA2 R1,R9,R2,R3;')[0].stall == 4

    isetp = 'ISETP.GE.AND P0,PT,R4,2,PT; ISETP.NE.OR P0,PT,R3,RZ,!P0;'
    assert controls(isetp, None)[0].stall == 6
    assert controls(isetp)[0].stall == 5
    assert controls(isetp.replace('P0,PT,R3', 'P2,PT,R3').replace('!P0;', '!P1;'))[0].stall == 1

    iadd = 'IADD R3,R36,R3; IMAD R37,R3,UR4,R44;'
    assert controls(iadd, None)[0].stall == 6
    assert controls(iadd)[0].stall == 5
    assert controls(iadd.replace('R37,R3', 'R37,R8'))[0].stall == 1


def library_cases(tmp):
    def save(name, rules, aliases=None):
        path = tmp / name
        path.write_text(json.dumps({'format': 'sass-raw-gap-rules-v1', 'target': 'sm120',
                                    'instruction_sets': aliases or {}, 'rules': rules}))
        return path

    def rule(name, gap, **endpoints):
        return dict(id=name, when={'placement': 'any'}, gap_cycles=gap, evidence=['test'], **endpoints)

    src = 'IADD R9,R4,R5; FFMA R1,R9,R2,R3;'
    aliases = save('aliases', [], {'integer': [{'mnemonic': 'IADD'}]})
    unary = rule('producer-only', 5, producer={'set': 'integer'})
    p = save('producer', [unary])
    c = save('consumer', [rule('consumer-only', 4, consumer={
        'mnemonic': 'FFMA', 'access': {'slot': 'Ra', 'modifiers': {'negate': False}},
        'operands': {'Rb': {'modifiers': {'absolute': False}}}})])
    for profiles in ([aliases, p, c], [c, p, aliases]):
        assert controls(src, profiles)[0].stall == 4
        for modified in (src.replace('R1,R9', 'R1,-R9'), src.replace('R9,R2', 'R9,|R2|')):
            assert controls(modified, profiles)[0].stall == 5
        assert sum(x.stall for x in controls(src.replace('; ', '; NOP; '), profiles)[:2]) == 4
        assert controls('IADD R9,R4,R5; STS [RZ],R9;', profiles)[0].stall == 8
        assert controls('LDG.E R9,[{R2,R3}]; FFMA R1,R9,R2,R3;', profiles)[0].wr_sb != 7
    any_fp = rule('swizzle', 4, consumer={'variant': 'hfma2__RRR',
                        'access': {'slot': 'Ra', 'modifiers': {'swizzle': 'H0_H0'}}})
    sw = save('swizzle', [any_fp])
    src = 'HFMA2 R9,R4,R5,R6; HFMA2 R1,R9.H0_H0,R2,R3;'
    assert controls(src, sw)[0].stall == 4
    assert controls(src.replace('.H0_H0', ''), sw)[0].stall == 5
    rri = save('swizzle-rri', [rule('swizzle-rri', 4, consumer={'variant': 'hfma2__RRI',
               'access': {'slot': 'Rb', 'modifiers': {'swizzle': 'H0_H0'}}})])
    packed = 'HFMA2 R9,R4,R5,R6; HFMA2 R1,R2,R9.H0_H0,0f44003c00;'
    assert controls(packed, rri)[0].stall == 4
    assert controls(packed.replace('.H0_H0', ''), rri)[0].stall == 5
    reject(lambda: controls(src, [aliases, p, p]), 'duplicate rule')
    reject(lambda: controls(src, p), 'unknown set')
    cyclic = save('cycle', [], {'a': [{'set': 'b'}], 'b': [{'set': 'a'}]})
    reject(lambda: controls(src, cyclic), 'cycle')
    typo = save('typo', [dict(unary, producer={'mnemonic': 'IADD', 'acess': {}})])
    reject(lambda: controls(src, typo), 'unknown keys')

    # A guarded writer can survive its own next iteration. The first visit
    # qualifies for the short edge, the second visit has an intervening branch.
    from assembler.catalog_v2 import sm120_backend
    from assembler.cfg_schedule import fixed_gaps
    from assembler.operand import Sched
    from assembler.sass_cfg import control_flow
    from assembler.sass_dependencies import bind_instruction
    from assembler.sass_program import BoundProgram

    loop_rule = rule('first-visit', 1, producer={'variant': 'imad__RRR_RRR'},
                     consumer={'variant': 'imad_wide__RRR_RRR', 'access': {'slot': 'Rc', 'word': 1}})
    loop_rule['when']['placement'] = 'adjacent_in_block'
    matcher, _ = sm120_backend()
    model = matcher.db['latency_model'].with_raw_gap_rules(save('loop', [loop_rule]), matcher.db)
    loop = '#def_label(top) @P0 IMAD R9,R4,R5,R6; ' + WIDE + '; @P2 BRA #label(top); EXIT;'
    program = BoundProgram.parse(loop, matcher, unscheduled=True)
    cfg = control_flow(program.instructions, program.matches, program.labels)
    ops = [bind_instruction(i, m, matcher.db, model) for i, m in zip(program.instructions, program.matches)]
    violations = list(fixed_gaps(ops, cfg, [Sched(stall=1) for op in ops], model))
    assert any(g.path == (0, 1, 2, 0, 1) and g.required == 6 for g in violations)
    assert not any(g.path == (0, 1) for g in violations)

    # A forwarding override can shorten the table's RAW gap only to the
    # independent lower bound on this specific physical word.
    from unittest.mock import patch
    from assembler.scheduling_profile import PROFILE, ResourceGap
    floor = ResourceGap('TRUE', 'GPR', 'IMAD', 'IMAD', 'Rd', 'Rc', 3, index=9)
    with patch.object(PROFILE, 'resource_gaps', (floor,)):
        violations = list(fixed_gaps(ops, cfg, [Sched(stall=1) for op in ops], model))
        assert any(g.path == (0, 1) and g.required == 3 for g in violations)


def wide_on_device():
    # Inputs 1.0, 2.0 and 3.0 give different nonzero bit patterns on each FU.
    x, y, z = 0x3f800000, 0x40000000, 0x40400000
    results = [(x*y+z) & 0xffffffff, 0x40a00000, (x+y) & 0xffffffff, x^y^z]
    for (producer, hi, normal), value in zip(PRODUCERS, results, strict=True):
        for also_ra in (False, True):
            ra = 'R9' if also_ra else 'R2'
            src = '''#fn wide_check(out<8>) {
                LDC.64 {R14,R15},#param(out);
                S2R R16,SR_TID.X;
                IMAD.WIDE.U32 {R18,R19},R16,8,{R14,R15};
                MOV R2,7; MOV R3,11;
                MOV R4,0x3f800000; MOV R5,0x40000000; MOV R6,0x40400000;
                MOV R8,17; MOV R9,0x12345678;
                NOP;[7:7:{}:15:1]
            ''' + producer + '; ' + WIDE.replace('R2,', ra + ',') + ''';
                STG.E.64 [{R18,R19}],{R10,R11}; EXIT;
            }'''
            explicit = schedule_sass(src, latency_profile=PROFILE)
            assert producer + f';[7:7:{{}}:{normal if also_ra else hi}:' in explicit
            result = assemble_kernel(src, auto_schedule=True, latency_profile=PROFILE)
            mod = CudaModule(result.code)
            ptr = mod.devmem_alloc(256)
            try:
                mod.launch(result.kernel_name, grid=(1,), block=(32,), args=[ptr])
                mod.synchronize()
                actual = struct.unpack('<32Q', mod.device_read(ptr, 256))
                expected = ((value << 32) + 17 + (value if also_ra else 7)*11) % (1 << 64)
                assert actual == (expected,)*32, (producer, also_ra, hex(actual[0]), hex(expected))
            finally:
                mod.devmem_free(ptr)


if __name__ == '__main__':
    static_cases()
    with tempfile.TemporaryDirectory() as tmp:
        library_cases(Path(tmp))
    wide_on_device()
    print('RAW gap rules: scheduler, verifier, configuration and 8 full-warp GPU cases passed')
