"""Packed arithmetic, widening loads, and paired FP16 conversion."""
from array import array
import ctypes as C
import struct

from experiments.sm120_schedule.benchmark import THREADS, checked_launches

GRIDS = {
    'half2_chain': (64, 4096, 16384),
    'bf16_chain': (64, 4096, 16384),
    'float4_chain': (64, 1024, 8192),
    'short_mix': (512, 4096, 32768),
    'half_convert': (512, 8192, 65536),
    'bf16_convert': (512, 8192, 65536),
}


def source(name):
    body = []
    if name == 'short_mix':
        out_ty, align = 'i32', 4
        body.extend(['%base = mul i32 %cta, 1024', '%offset = add i32 %base, %tid',
                     '%start = zext i32 %offset to i64'])
        value = '%id'
        for j in range(8):
            body.extend([
                f'%i{j} = add i64 %start, {128*j}',
                f'%px{j} = getelementptr i16, ptr %x, i64 %i{j}',
                f'%py{j} = getelementptr i8, ptr %y, i64 %i{j}',
                f'%a{j} = load i16, ptr %px{j}, align 2',
                f'%b{j} = load i8, ptr %py{j}, align 1',
                f'%sx{j} = sext i16 %a{j} to i32',
                f'%zx{j} = zext i8 %b{j} to i32',
                f'%m{j} = mul i32 {value}, %zx{j}',
                f'%v{j} = add i32 %m{j}, %sx{j}',
            ])
            value = f'%v{j}'
    else:
        ty, size, rounds = {
            'half2_chain': ('<2 x half>', 4, 96),
            'bf16_chain': ('<2 x bfloat>', 4, 96),
            'float4_chain': ('<4 x float>', 16, 32),
            'half_convert': ('<2 x float>', 8, 0),
            'bf16_convert': ('<2 x float>', 8, 0),
        }[name]
        out_ty, align = ty, size
        body.extend([f'%px = getelementptr {ty}, ptr %x, i64 %i',
                     f'%py = getelementptr {ty}, ptr %y, i64 %i',
                     f'%a = load {ty}, ptr %px, align {size}',
                     f'%b = load {ty}, ptr %py, align {size}'])
        value = '%a'
        for j in range(rounds):
            body.extend([f'%m{j} = fmul contract {ty} {value}, %b',
                         f'%v{j} = fadd contract {ty} %m{j}, %a'])
            value = f'%v{j}'
        if name.endswith('_convert'):
            out_ty = '<2 x half>' if name == 'half_convert' else '<2 x bfloat>'
            align, value = 4, '%half'
            body.extend([f'%s = fadd {ty} %a, %b', f'%half = fptrunc {ty} %s to {out_ty}'])
    ops = '\n  '.join(body)
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
define void @{name}(ptr %out, ptr %x, ptr %y) {{
entry:
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %cta = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base_out = mul i32 %cta, 128
  %id = add i32 %base_out, %tid
  %i = zext i32 %id to i64
  {ops}
  %po = getelementptr {out_ty}, ptr %out, i64 %i
  store {out_ty} {value}, ptr %po, align {align}
  ret void
}}
"""


def make_inputs(name, n, rng):
    if name == 'short_mix':
        return [rng.randbytes(n*16), rng.randbytes(n*8)]
    width = 2 if name in ('half2_chain', 'bf16_chain') else 4
    count = (4 if name == 'float4_chain' else 2) * n
    x, y = [bytearray(rng.randbytes(count*width)) for _ in range(2)]
    if name == 'bf16_chain':
        # Round repeated updates to BF16 with y in [0.9375, 1).
        x[1::2] = y[1::2] = b'\x3f' * count
        x[::2] = x[::2].translate(bytes(i | 128 for i in range(256)))
        y[::2] = y[::2].translate(bytes(112 + i % 16 for i in range(256)))
    elif width == 2:
        # Two independent half lanes. Keep y in [0.875, 1).
        x[1::2] = b'\x3c' * count
        y[1::2] = b'\x3b' * count
    else:
        x[3::4] = y[3::4] = b'\x3f' * count
        if name == 'float4_chain':
            y[2::4] = b'\x7f' * count
    return [x, y]


def bf16_word(value):
    bits, = struct.unpack('<I', struct.pack('<f', value))
    return (bits + 0x7fff + ((bits >> 16) & 1)) >> 16


def bf16_value(word):
    return struct.unpack('<f', struct.pack('<I', word << 16))[0]


def reference(name, n, x, y):
    if name == 'short_mix':
        signed = memoryview(x).cast('h')
        result = array('I')
        for i in range(n):
            start = i // THREADS * 8 * THREADS + i % THREADS
            value = i
            for j in range(start, start + 8*THREADS, THREADS):
                value = (value*y[j] + signed[j]) & 0xffffffff
            result.append(value)
        return result.tobytes()
    if name == 'bf16_chain':
        result = array('H')
        for u, v in zip(memoryview(x).cast('H'), memoryview(y).cast('H'), strict=True):
            a, b = bf16_value(u), bf16_value(v)
            value = a
            for _ in range(96):
                value = bf16_value(bf16_word(value*b + a))
            result.append(bf16_word(value))
        return result.tobytes()
    half = struct.Struct('<e')
    if name == 'half2_chain':
        result = bytearray()
        for (a,), (b,) in zip(half.iter_unpack(x), half.iter_unpack(y), strict=True):
            value = a
            for _ in range(96):
                # The small binary16 products and addends fit exactly
                # in binary64. Round to half once after the fused operation.
                value, = half.unpack(half.pack(value*b + a))
            result.extend(half.pack(value))
        return bytes(result)
    pairs = zip(memoryview(x).cast('f'), memoryview(y).cast('f'), strict=True)
    if name.endswith('_convert'):
        rounded = array('f', (a+b for a, b in pairs))
        if name == 'bf16_convert':
            return array('H', map(bf16_word, rounded)).tobytes()
        return b''.join(map(half.pack, rounded))
    fmaf = C.CDLL('libm.so.6').fmaf
    fmaf.argtypes, fmaf.restype = [C.c_float]*3, C.c_float
    result = array('f')
    for a, b in pairs:
        value = a
        for _ in range(32):
            value = fmaf(value, b, a)
        result.append(value)
    return result.tobytes()


def run_shape(modules, name, grid, n, rng, *, timing=None):
    if n != grid * THREADS or THREADS != 128:
        raise ValueError('packed kernels require full 128-thread CTAs')
    inputs = make_inputs(name, n, rng)
    expected = None if timing else reference(name, n, *inputs)
    return checked_launches(modules, name, grid, inputs, lambda out, x, y: [out, x, y],
                            expected, timing=timing, words=4 if name == 'float4_chain' else 1)
