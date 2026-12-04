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
from sassdbg.cubin import _sections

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
field = dict(match.variant['encoding'][0], operation=['unknown'])
invalid = replace(match, variant=dict(match.variant, encoding=[field]))
try:
    encoder.encode(invalid)
except EncodeError as e:
    assert f"{match.variant['class']}.{field['name']}" in str(e)
else:
    raise AssertionError('unknown encoding primitive accepted')
print('bound program: one binding per instruction, CLI/API parity, EIATTR and diagnostics passed')
