"""FP64 arithmetic chains with host binary64 checks and a pure FMA control."""
from array import array
import ctypes as C
import math
import struct

from experiments.sm120_schedule.benchmark import THREADS, checked_launches


FMA = 'fma64x32'
GRIDS = {name: (64, 512, 4096) for name in ('fdiv64', 'sqrt64', 'fdiv64x4', 'sqrt64x4', FMA)}


def length(name):
    return 32 if name == FMA else 4 if name.endswith('x4') else 1


def source(name):
    sqrt = name.startswith('sqrt')
    args = '' if sqrt else ', ptr %y'
    body = []
    if not sqrt:
        body += ['%py = getelementptr double, ptr %y, i64 %i', '%b = load double, ptr %py, align 8']
    value = '%a'
    for j in range(length(name)):
        if sqrt:
            op = f'call double @llvm.sqrt.f64(double {value})'
        elif name == FMA:
            op = f'call double @llvm.fma.f64(double {value}, double %b, double 0.0625)'
        else:
            op = f'fdiv double {value}, %b'
        body.append(f'%v{j} = {op}')
        value = f'%v{j}'
    steps = '\n  '.join(body)
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare double @llvm.sqrt.f64(double)
declare double @llvm.fma.f64(double, double, double)
define void @{name}(ptr %out, ptr %x{args}) {{
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %block = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %block, 128
  %id = add i32 %base, %t
  %i = zext i32 %id to i64
  %px = getelementptr double, ptr %x, i64 %i
  %a = load double, ptr %px, align 8
  {steps}
  %dst = getelementptr double, ptr %out, i64 %i
  store double {value}, ptr %dst, align 8
  ret void
}}
"""


def reference(name, inputs):
    x, *y = [memoryview(data).cast('d') for data in inputs]
    out = array('d')
    fma = C.CDLL('libm.so.6').fma
    fma.argtypes, fma.restype = [C.c_double] * 3, C.c_double
    for i, value in enumerate(x):
        for _ in range(length(name)):
            if name == FMA:
                value = fma(value, y[0][i], 0.0625)
            elif y:
                value /= y[0][i]
            else:
                value = math.sqrt(value)
        out.append(value)
    return out.tobytes()


def normal(count, rng):
    # Both exponents around one, positive inputs in [0.5, 2).
    data = bytearray(rng.randbytes(count * 8))
    data[7::8] = b'\x3f' * count
    data[6::8] = data[6::8].translate(bytes(0xe0 | (i & 31) for i in range(256)))
    return data


def check_exponents(modules, name, rng, grid=128):
    # Finite signed values. Keep square-root inputs nonnegative and
    # divisors nonzero so all paths have a unique bitwise reference.
    n = grid * THREADS
    inputs = []
    for j in range(1 if name.startswith('sqrt') else 2):
        words = array('Q')
        for i in range(n):
            exponent = (i if not j else 1031*i + 37) % 2047
            word = (exponent << 52) | rng.getrandbits(52)
            if not name.startswith('sqrt'):
                word = (word or 1) | (rng.getrandbits(1) << 63)
            words.append(word)
        inputs.append(words.tobytes())
    return checked_launches(modules, name, grid, inputs, lambda *p: list(p),
                            reference(name, inputs), timing=None, words=2)


def run_shape(modules, name, grid, n, rng, *, timing=None):
    inputs = [normal(n, rng) for _ in range(1 if name.startswith('sqrt') else 2)]
    expected = None
    if timing is None:
        tiny, one, two = 1 << 52, 0x3ff << 52, 0x400 << 52
        high, sign = (0x7ff << 52) - 1, 1 << 63
        samples = [(x, two) for x in (0, sign, 1, tiny - 1, tiny, tiny + 1, one, high)]
        if len(inputs) > 1:
            samples += [(1, 1), (tiny, tiny - 1), (high, high), (one, 1), (one, high),
                        (one | sign, two), (one, one | sign)]
        for i, (x, y) in enumerate(samples):
            struct.pack_into('<Q', inputs[0], i * 8, x)
            if len(inputs) > 1:
                struct.pack_into('<Q', inputs[1], i * 8, y)
        expected = reference(name, inputs)
    return checked_launches(modules, name, grid, inputs, lambda *p: list(p),
                            expected, timing=timing, words=2)
