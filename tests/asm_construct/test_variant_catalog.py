"""Private sm120 pilot descriptions, native encodings and shared effects."""
import json
from contextlib import redirect_stderr
from io import StringIO
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import assemble_flat, assemble_kernel, parse_sass, verify_sass
from assembler.sass_dependencies import bind_instruction
from assembler.sass_depcheck import extract_instr
from assembler.sass_latencies import sm120_model
from assembler.sass_matcher import create_matcher
from assembler.sass_variants import catalog
from sassdbg.lift import decode_bracket
from tools.import_sass_variants import generate

matcher = create_matcher(str(ROOT / 'sm120.json'))
model = sm120_model()
assert json.loads(json.dumps(generate(matcher.db))) == catalog()

# Native sm120 ptxas words: two inline fma.rn.f32 operations following
# global loads and cp.async.wait_group 0, plus tests/bssy_test.cu.
native = [
    ('FFMA R5,R5,R4,R0', 0x0000000405057223, 0x004fc80000000000),
    ('FFMA R5,R5,0f3fa00000,R4', 0x3fa0000005057823, 0x000fca0000000004),
    ('LDG.E R0,desc[{UR4,UR5}][{R2,R3}+0x8]', 0x0000080402007981, 0x002ea8000c1e1900),
    ('DEPBAR.LE SB0,0', 0x000080000000791a, 0x000fc80000000000),
    ('@P0 BRA 0x40', 0x0000000000100947, 0x000fea0003800000),
    ('BSSY.RECONVERGENT B0,0xb0', 0x000000b000007945, 0x000fe20003800200),
    ('BSYNC.RECONVERGENT B0', 0x0000000000007941, 0x000fea0003800200),
]
covered = set()
for asm, lo, hi in native:
    src = asm + ';' + decode_bracket(lo, hi)
    assert assemble_flat(src, arch='sm120') == [(lo, hi)], asm
    inst, = parse_sass(src)
    match = matcher.match(inst)
    form = match.description
    covered.add(form['source_class'])
    flow = form['flow']
    assert flow['pc'] == ('branch' if inst.mnemonic == 'BRA' else 'next')
    if inst.mnemonic == 'BRA':
        assert flow['base'] == 'next_pc' and match.slot_map[flow['target']] == 64
        assert match.slot_map[flow['guards'][0]] == 0
    if inst.mnemonic in ('BSSY', 'BSYNC'):
        assert match.slot_map[flow['barrier']] == 0
    assert flow.get('sync') == {'BSSY':'arm', 'BSYNC':'join'}.get(inst.mnemonic)
assert covered == catalog()['variants'].keys()


def check_effects(asm, reads, writes):
    inst, = parse_sass(asm + ';[7:7:{}:5:1]')
    match = matcher.match(inst)
    info = extract_instr(inst, match, matcher.db)
    op = bind_instruction(inst, match, matcher.db, model)
    files = {'GPR':'R','UGPR':'UR','PRED':'P','UPRED':'UP'}
    def names(keys):
        return {(files.get(f, f), i) for f, i in keys}
    assert info.uses == names(op.reads) == reads, asm
    assert info.defs == names(op.writes) == writes, asm
    assert info.partial_defs == names(op.partial), asm


check_effects('LDG.E R63,desc[{UR4,UR5}][{R2,R3}]',
              {('UR',4),('UR',5),('R',2),('R',3)}, {('R',63)})
for mnemonic, file, src, bank in [('R2P','P','R','PR'), ('UR2UP','UP','UR','UPR')]:
    check_effects(f'{mnemonic} {bank},{src}2,0x5',
                  {(file,i) for i in range(7)} | {(src,2)}, {(file,0),(file,2)})
for i, half in enumerate(['LO','HI']):
    check_effects(f'RPCMOV.32 Rpc.{half},R1', {('R',1)}, {('RPC',i)})
    check_effects(f'RPCMOV.32 R1,Rpc.{half}', {('RPC',i)}, {('R',1)})

for reg in (62, 63, 64):
    body = (f'LDG.E R{reg},[{{R2,R3}}];[0:7:{{}}:2:0]\n'
            f'MOV R9,R{reg};[7:7:{{}}:1:0]\nEXIT;[7:7:{{}}:5:1]')
    src = '#fn k() {\n' + body + '\n}'
    for check in (verify_sass, lambda s: assemble_kernel(s, strict_deps=True)):
        try:
            with redirect_stderr(StringIO()):
                check(src)
        except ValueError as error:
            assert 'req' in str(error) and str(reg) in str(error), error
        else:
            raise AssertionError(f'unchecked R{reg}')
print('variant catalog, native words and shared physical effects passed')
