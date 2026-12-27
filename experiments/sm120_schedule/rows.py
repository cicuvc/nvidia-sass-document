"""A single warp reduces or normalizes 128 finite float32 logits."""
from array import array
from ctypes import c_float
from functools import partial
import math
from pathlib import Path

from experiments.sm120_schedule.benchmark import checked_launches

EXAMPLE = Path(__file__).resolve().parents[2] / 'llvm-sass/examples/softmax128.ll'
GRIDS = {name: (64, 2048, 32768) for name in ('rowmax128', 'rowsum128', 'softmax128')}
ROW = 128
WARP = 32


def source(name):
    if name == 'softmax128':
        return EXAMPLE.read_text()
    add = name == 'rowsum128'
    fn, initial = ('fadd', 'float 0.0, ') if add else ('fmax', '')
    op = 'call reassoc' if add else 'call'
    body = []
    prev = '%init'
    for d in (1, 2, 4, 8, 16):
        body.append(f'%n{d} = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float {prev}, i32 {d}, i32 31)')
        if add:
            body.append(f'%s{d} = fadd float {prev}, %n{d}')
        else:
            body.append(f'%s{d} = call float @llvm.maxnum.f32(float {prev}, float %n{d})')
        prev = f'%s{d}'
    steps = '\n  '.join(body)
    arg = 'float, ' if add else ''
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare float @llvm.vector.reduce.{fn}.v4f32({arg}<4 x float>)
declare float @llvm.maxnum.f32(float, float)
declare float @llvm.nvvm.shfl.sync.bfly.f32(i32, float, i32, i32)

define void @{name}(ptr %out, ptr %in) denormal_fpenv(float: preservesign) {{
  %thread = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %block = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %size = call i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
  %base = mul i32 %block, %size
  %i = add i32 %base, %thread
  %index = zext i32 %i to i64
  %src = getelementptr <4 x float>, ptr %in, i64 %index
  %dst = getelementptr float, ptr %out, i64 %index
  %x = load <4 x float>, ptr %src, align 16
  %init = {op} float @llvm.vector.reduce.{fn}.v4f32({initial}<4 x float> %x)
  {steps}
  store float {prev}, ptr %dst, align 4
  ret void
}}
"""


def reduction_reference(data, add):
    values = memoryview(data).cast('f')
    out = array('f')
    for start in range(0, len(values), ROW):
        row = values[start:start+ROW]
        if add:
            # Each adjacent pair of lanes combines equal-sized subtrees.
            while len(row) > 1:
                row = [c_float(a + b).value for a, b in zip(row[::2], row[1::2], strict=True)]
            value = row[0]
        else:
            value = max(row)
        out.extend([value] * WARP)
    return out.tobytes()


def validate_softmax(data, result):
    values, got = (memoryview(blob).cast('f') for blob in (data, result))
    if len(values) != len(got) or len(values) % ROW:
        raise ValueError('softmax requires whole 128-element rows')
    for start in range(0, len(got), ROW):
        row, output = values[start:start+ROW], got[start:start+ROW]
        peak = max(row)
        weights = [math.exp(x - peak) for x in row]
        total = math.fsum(weights)
        if not all(0 <= x <= 1 for x in output):
            raise AssertionError(f'row {start//ROW} contains an invalid probability')
        error = max(abs(w/total - x) for w, x in zip(weights, output, strict=True))
        if error >= 5e-7 or abs(1 - math.fsum(output)) >= 5e-7:
            raise AssertionError(f'row {start//ROW} softmax error {error}, sum {math.fsum(output)}')


def inputs(n, rng, timing):
    if timing:
        # Uniform signs and random mantissas with absolute values in [2, 8).
        data = bytearray(rng.randbytes(n * 16))
        data[3::4] = data[3::4].translate(bytes((x & 0x80) | 0x40 for x in range(256)))
        return bytes(data)
    values = array('f')
    for i in range(n // WARP):
        scale = (1., 10., 35., 500., 1e6)[i % 5]
        if i % 13 == 3:
            values.extend([1e30 if i % 2 else -100.] * ROW)
        elif i % 13 == 8:
            values.extend([-1e30, 1e30] * (ROW // 2))
        else:
            values.extend(rng.uniform(-scale, scale) for _ in range(ROW))
    return values.tobytes()


def run_shape(modules, name, grid, n, rng, *, timing=None):
    data = inputs(n, rng, timing)
    expected = validate = None
    softmax = name == 'softmax128'
    if not timing:
        if softmax:
            validate = partial(validate_softmax, data)
        else:
            expected = reduction_reference(data, name == 'rowsum128')
    return checked_launches(modules, name, grid, [data], lambda out, src: [out, src], expected,
                            words=4 if softmax else 1, timing=timing, validate_reference=validate)
