"""Direct MMA intrinsics on one 16 x 8 output tile per warp."""

import struct

from experiments.sm120_schedule.benchmark import THREADS, checked_launches

GRIDS = {'hmma1': (512, 8192, 32768), 'hmma64': (64, 1024, 4096)}
TILE = '{ float, float, float, float }'
MMA = '@llvm.nvvm.mma.m16n8k16.row.col.bf16'


def source(name):
    count = int(name.removeprefix('hmma'))
    body = []
    for v, typ, n in (('A', 'i32', 4), ('B', 'i32', 2), ('C', 'float', 4)):
        for j in range(n):
            body.append(f'%{v}{j} = extractelement <{n} x {typ}> %{v}, i32 {j}')
    lhs = ', '.join(f'i32 %{v}{j}' for v, n in [('A', 4), ('B', 2)] for j in range(n))
    acc = '%C'
    for index in range(count):
        rhs = ', '.join(f'float {acc}{j}' for j in range(4))
        result = f'%r{index}'
        body.append(f'{result} = call {TILE} {MMA}({lhs}, {rhs})')
        acc = f'%v{index}_'
        for j in range(4):
            body.append(f'{acc}{j} = extractvalue {TILE} {result}, {j}')
    previous = 'poison'
    for j in range(4):
        body.append(f'%d{j} = insertelement <4 x float> {previous}, float {acc}{j}, i32 {j}')
        previous = f'%d{j}'
    steps = '\n  '.join(body)
    return f"""declare {TILE} {MMA}(i32, i32, i32, i32, i32, i32, float, float, float, float)
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()

define void @{name}(ptr %out, ptr %a, ptr %b, ptr %c) {{
entry:
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %cta = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %cta, 128
  %id = add i32 %base, %tid
  %i = zext i32 %id to i64
  %ap = getelementptr <4 x i32>, ptr %a, i64 %i
  %bp = getelementptr <2 x i32>, ptr %b, i64 %i
  %cp = getelementptr <4 x float>, ptr %c, i64 %i
  %dp = getelementptr <4 x float>, ptr %out, i64 %i
  %A = load <4 x i32>, ptr %ap, align 16
  %B = load <2 x i32>, ptr %bp, align 8
  %C = load <4 x float>, ptr %cp, align 16
  {steps}
  store <4 x float> %d3, ptr %dp, align 16
  ret void
}}
"""


def tile(rng, rounds):
    """Independent dense matrix products on small, exactly representable integers."""
    a = [[rng.randint(-4, 4) for _ in range(16)] for _ in range(16)]
    b = [[rng.randint(-4, 4) for _ in range(8)] for _ in range(16)]
    c = [[rng.randint(-31, 31) for _ in range(8)] for _ in range(16)]
    d = [[c[i][j] + rounds * sum(a[i][k] * b[k][j] for k in range(16))
          for j in range(8)] for i in range(16)]
    data = [bytearray() for _ in range(4)]
    for lane in range(32):
        g, t = divmod(lane, 4)
        for k in (2*t, 2*t+8):
            for row in (g, g+8):
                for x in a[row][k:k+2]:
                    data[0].extend(struct.pack('<f', x)[2:])
            for m in (k, k+1):
                data[1].extend(struct.pack('<f', b[m][g])[2:])
        for row in (g, g+8):
            data[2].extend(struct.pack('<2f', *c[row][2*t:2*t+2]))
            data[3].extend(struct.pack('<2f', *d[row][2*t:2*t+2]))
    return data


def run_shape(modules, name, grid, n, rng, *, timing=None):
    if n != grid * THREADS:
        raise ValueError('matrix tests require full CTAs')
    if timing:
        # Broad, finite positive operands. Native and direct must match bitwise.
        inputs = []
        for size, width in ((16, 2), (8, 2), (16, 4)):
            data = bytearray(rng.randbytes(n * size))
            data[width-1::width] = b'\x3f' * (len(data) // width)
            inputs.append(data)
        expected = None
    else:
        rounds = int(name.removeprefix('hmma'))
        tiles = [tile(rng, rounds) for _ in range(n // 32)]
        *inputs, expected = (b''.join(parts) for parts in zip(*tiles, strict=True))
    return checked_launches(modules, name, grid, inputs, lambda *args: list(args),
                            expected, timing=timing, words=4)
