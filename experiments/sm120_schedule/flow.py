"""Equivalent CUDA and LLVM workloads with PHIs, backedges or a partial final CTA."""

from array import array
import ctypes as C
from pathlib import Path
import struct

from experiments.sm120_schedule.benchmark import THREADS, checked_launches, reference as base_reference


ROOT = Path(__file__).resolve().parents[2]
# The second launch argument here is n for reduce_tail and rounds for loops.
SHAPES = {
    'reduce_tail': [(g, THREADS * g - 37) for g in (512, 8192, 65536)],
    'imad_loop': [(64, 512), (1024, 256)],
    'ffma_loop': [(64, 512), (1024, 256)],
    'warp_loop': [(64, 256), (1024, 128)],
}


def source(name):
    if name == 'reduce_tail':
        return (ROOT / 'llvm-sass/examples/reduce_tail.ll').read_text()
    body, acc = [], '%acc'
    ty = 'float' if name == 'ffma_loop' else 'i32'
    setup, decl = '', ''
    if name == 'imad_loop':
        setup = '%factor = or i32 %x, 1'
        for k in range(32):
            body.extend([f'%m{k} = mul i32 {acc}, %factor', f'%v{k} = add i32 %m{k}, %idx'])
            acc = f'%v{k}'
    elif name == 'ffma_loop':
        decl = 'declare float @llvm.fma.f32(float, float, float)'
        # LLVM's hexadecimal fp32 constants use exact double precision encodings.
        coeff = struct.pack('>d', C.c_float(0.9999).value).hex()
        for k in range(32):
            body.append(f'%v{k} = call float @llvm.fma.f32(float {acc}, float 0x{coeff}, float 1.0)')
            acc = f'%v{k}'
    elif name == 'warp_loop':
        decl = 'declare i32 @llvm.nvvm.shfl.sync.bfly.i32(i32, i32, i32, i32)'
        for k in (1, 2, 4, 8, 16):
            body.extend([
                f'%exchange{k} = call i32 @llvm.nvvm.shfl.sync.bfly.i32('
                f'i32 -1, i32 {acc}, i32 {k}, i32 31)',
                f'%m{k} = mul i32 %exchange{k}, 2',
                f'%a{k} = add i32 {acc}, %idx',
                f'%v{k} = add i32 %m{k}, %a{k}',
            ])
            acc = f'%v{k}'
    else:
        raise ValueError(name)
    ops = '\n  '.join(body)
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
{decl}
define void @{name}(ptr %out, ptr %input, i32 %rounds) {{
entry:
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %cta = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %cta, 128
  %idx = add i32 %base, %tid
  %i = zext i32 %idx to i64
  %px = getelementptr {ty}, ptr %input, i64 %i
  %x = load {ty}, ptr %px, align 4
  {setup}
  %empty = icmp eq i32 %rounds, 0
  br i1 %empty, label %done, label %loop
loop:
  %r = phi i32 [0, %entry], [%next, %loop]
  %acc = phi {ty} [%x, %entry], [{acc}, %loop]
  {ops}
  %next = add i32 %r, 1
  %stop = icmp eq i32 %next, %rounds
  br i1 %stop, label %done, label %loop
done:
  %res = phi {ty} [%x, %entry], [{acc}, %loop]
  %po = getelementptr {ty}, ptr %out, i64 %i
  store {ty} %res, ptr %po, align 4
  ret void
}}
"""


def checks(name):
    if name == 'reduce_tail':
        return [(4, n) for n in (0, 1, 31, 32, 127, 128, 129, 195, 511, 512)]
    return [(4, n) for n in (0, 1, 7, 16)]


def reference(name, grid, n, data):
    if name == 'reduce_tail':
        words = memoryview(data).cast('I')[:n]
        return array('I', (sum(words[i:i+THREADS]) & 0xffffffff
                           for i in range(0, grid * THREADS, THREADS))).tobytes()
    if name == 'ffma_loop':
        fmaf = C.CDLL('libm.so.6').fmaf
        fmaf.argtypes, fmaf.restype = [C.c_float] * 3, C.c_float
        values = array('f')
        for x in memoryview(data).cast('f'):
            for _ in range(n * 32):
                x = fmaf(x, 0.9999, 1)
            values.append(x)
        return values.tobytes()
    baseline = {'imad_loop': 'imad_chain', 'warp_loop': 'warp_shuffle'}[name]
    return base_reference(baseline, grid, n, data)


def run_shape(modules, name, grid, n, rng, *, timing=None):
    src = bytearray(rng.randbytes(4 * grid * THREADS))
    if name == 'ffma_loop':
        src[3::4] = b'\x3f' * (grid * THREADS)
    expected = None if timing else reference(name, grid, n, src)
    # A reduction writes exactly one word per CTA. Guard the rest of the buffer.
    return checked_launches(modules, name, grid, [src], lambda out, x: [out, x, n], expected,
                            timing=timing, active=grid if name == 'reduce_tail' else None)
