"""Shared lowering, final-PC metadata and private encoder diagnostics (CPU)."""
from dataclasses import replace
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import _make_matcher_encoder, _prepare_program, assemble_kernel, schedule_sass, verify_sass
from assembler.sass_elf import CubinBuilder
from assembler.sass_encoder import EncodeError
from assembler.sass_metadata import CodeMetadata
from assembler.sass_parser import Lexer
from sassdbg.cubin import _sections

mixed_lines = "// comment\r\n\rNOP;\n\n# comment\r\nEXIT;"
tokens = Lexer(mixed_lines).tokenize()
assert [(t.text, t.line) for t in tokens if t.type == 'IDENT'] == [('NOP', 2), ('EXIT', 5)]
for token in tokens:
    assert mixed_lines.startswith(token.text, token.col)
    assert token.line == 1 + mixed_lines.count('\n', 0, token.col)

fixture = Path(__file__).with_name('mbarrier_builtins_sm120.sass')
source = re.sub(r';\[[^\]\n]+\]', ';', fixture.read_text())
matcher, encoder = _make_matcher_encoder()
with patch.object(matcher, 'match', wraps=matcher.match) as calls:
    kernel = assemble_kernel(source, auto_schedule=True)
    assert calls.call_count == len(kernel.encoded) == 32
rendered = schedule_sass(source)
verify_sass(rendered)
assert 'NUM_MBARRIERS(1)' in rendered and '#!mbarrier_' not in rendered
assert assemble_kernel(rendered).code == kernel.code

with TemporaryDirectory() as tmp:
    src, elf, raw = (Path(tmp) / name for name in ('test.sass', 'test.cubin', 'test.bin'))
    src.write_text(source)
    proc = subprocess.run([sys.executable, '-m', 'assembler.sass_asm', str(src),
                           '--auto-schedule', '-o', str(elf), '--dump-text', str(raw)],
                          cwd=ROOT, capture_output=True, text=True, check=True)
    assert '__bi_mbarrier_wait_' in proc.stdout
    assert elf.read_bytes() == kernel.code
    assert raw.read_bytes() == b''.join(struct.pack('<QQ', *w) for w in kernel.encoded)

body = """#fn meta() {
IADD3 R0, PT, PT, R2, 0xfa, RZ;
LDG.E.128 {R28,R29,R30,R31}, desc[{UR4,UR5}][{R2,R3}];
BAR.SYNC 2;
EXIT;
}"""
body = body.replace(";", ";[7:7:{}:5:1]")
program, _, _ = _prepare_program(body)
meta = CodeMetadata.collect(program, matcher.db)
assert (meta.max_gpr, meta.barriers, meta.exits) == (31, 3, [48]), meta
elf = assemble_kernel(body, check_deps=False).code
info = next(s for s in _sections(elf) if s.name == '.nv.info')
assert struct.unpack_from('<BBHII', elf, info.off)[-1] == 40
# Reusing the raw builder must discard the previous program's inferred PCs
# and register count. Its raw-word entry point is used by the debugger.
builder = CubinBuilder()
builder.set_code(program.encode(encoder), metadata=meta)
builder.build()
raw_words = [kernel.encoded[-1]]
builder.set_code(raw_words)
fresh = CubinBuilder()
fresh.set_code(raw_words)
assert builder.build() == fresh.build()
mbar_program, _, _ = _prepare_program(rendered)
mbar_meta = CodeMetadata.collect(mbar_program, matcher.db)
assert len(mbar_meta.mbarriers) == 7
assert mbar_meta.mbarriers == builder._compute_mbarrier_offsets(kernel.encoded)

match = program.matches[0]
record = match.variant['record']
field = dict(record['encoding']['fields'][0], value={'op': 'unknown', 'args': []})
invalid_record = dict(record, encoding=dict(record['encoding'], fields=[field]))
invalid = replace(match, variant=dict(match.variant, record=invalid_record))
try:
    encoder.encode(invalid)
except EncodeError as e:
    assert f"{match.variant['class']}.{field['id']}" in str(e)
else:
    raise AssertionError('unknown encoding primitive accepted')
# Keep the old target files inaccessible while exercising the public frontend.
from unittest.mock import patch
from assembler.catalog_v2 import sm120_backend
from assembler import assemble, assemble_flat
from tools.cubin_reader import ELFReader, parse_eiattr

sm120_backend.cache_clear()
with patch('assembler.sass_isa.load_isa', side_effect=AssertionError('old ISA loaded')), \
     patch('assembler.sass_variants.catalog', side_effect=AssertionError('v1 catalog loaded')):
    bare = """#fn annotated() {
#def_label(marker)
NOP;
VOTE.ANY R0,PT,PT;
EXIT;
}"""
    inputs = {"marker": {"mbarrier_source": {"pending_count_ur": 7}}, 1: {"warp_wide_site": True}}
    # VOTE currently has explicit controls in hand-scheduled programs.
    fixed = bare.replace(";", ";[7:7:{}:1:0]")
    elf = ELFReader(assemble(fixed, instruction_inputs=inputs))
    attrs = dict(parse_eiattr(elf.section('.nv.info._Z9annotated')))
    assert attrs[0x31] == struct.pack('<I', 16)
    assert attrs[0x39] == struct.pack('<4I', 0, 255, 0, 0x70107)
    flat = "MOV R4,1; IADD3 R5,R4,RZ,RZ;"
    explicit = schedule_sass(flat)
    verify_sass(explicit)
    assert assemble_flat(flat, auto_schedule=True) == assemble_flat(explicit)

    indexed = "#fn indexed() {\nMOV R[UR5],R16;\nMOV R18,R42;\nEXIT;\n}"
    ranges = {0: {"dynamic_register_range": {"URd": [40, 43]}}}
    scheduled = schedule_sass(indexed, instruction_inputs=ranges)
    verify_sass(scheduled, instruction_inputs=ranges)
    binary = assemble_kernel(indexed, auto_schedule=True, instruction_inputs=ranges).code
    budgets = [struct.unpack("<II", value)[1] for kind, value in
               parse_eiattr(ELFReader(binary).section(".nv.info")) if kind == 0x2f]
    assert len(budgets) == 1 and budgets[0] >= 44

print('bound program: one binding per instruction, CLI/API parity, EIATTR and diagnostics passed')
