"""One warp multiplies two row-major 16x16 BF16 tiles staged asynchronously."""

from array import array

from experiments.sm120_schedule.benchmark import checked_launches

THREADS = 32
ROUNDS = {'staged_mma': 1, 'staged_mma8': 8, 'staged_mma32': 32}
GRIDS = {name: (64, 2048, 32768) for name in ROUNDS}
FRAGMENT = '{i32, i32, i32, i32}'
RESULT = '{float, float, float, float}'
COPY = 'llvm.nvvm.cp.async.cg.shared.global.16'
LOAD = 'llvm.nvvm.ldmatrix.sync.aligned.m8n8.x4'
MMA = 'llvm.nvvm.mma.m16n8k16.row.col.bf16'


def source(name):
    body = []
    for matrix in ('a', 'b'):
        body += [f'%g{matrix} = getelementptr <4 x i32>, ptr addrspace(1) %{matrix}, i64 %i',
                 f'%s{matrix} = getelementptr <4 x i32>, ptr addrspace(3) @{matrix}, i32 %t',
                 f'call void @{COPY}(ptr addrspace(3) %s{matrix}, ptr addrspace(1) %g{matrix})',
                 'call void @llvm.nvvm.cp.async.commit.group()']
    # Four 8x8 quadrants in column-major quadrant order. The low and
    # high pairs of B registers each supply one 16x8 product.
    body += ['%row = and i32 %t, 15', '%side = lshr i32 %t, 4',
             '%twice = shl i32 %row, 1', '%seg = add i32 %twice, %side']
    for matrix, transpose, count in (('a', '', 1), ('b', '.trans', 0)):
        body += [f'%p{matrix} = getelementptr <4 x i32>, ptr addrspace(3) @{matrix}, i32 %seg',
                 f'call void @llvm.nvvm.cp.async.wait.group(i32 {count})',
                 'call void @llvm.nvvm.bar.warp.sync(i32 -1)',
                 f'%f{matrix} = call {FRAGMENT} @{LOAD}{transpose}.b16.p3(ptr addrspace(3) %p{matrix})']
        body += [f'%{matrix}{j} = extractvalue {FRAGMENT} %f{matrix}, {j}' for j in range(4)]
    acc = [['float 0.0'] * 4 for _ in range(2)]
    for step in range(ROUNDS[name]):
        for col in range(2):
            args = [*(f'i32 %a{j}' for j in range(4)),
                    *(f'i32 %b{2 * col + j}' for j in range(2)), *acc[col]]
            result = f'%d{step}_{col}'
            body.append(f'{result} = call {RESULT} @{MMA}({", ".join(args)})')
            body += [f'{result}_{j} = extractvalue {RESULT} {result}, {j}' for j in range(4)]
            acc[col] = [f'float {result}_{j}' for j in range(4)]
    # Each lane owns two adjacent columns of four different quadrants.
    body += ['%r = lshr i32 %t, 2', '%c = and i32 %t, 3',
             '%tilebase = shl i32 %tile, 7', '%line = shl i32 %r, 3',
             '%offset = add i32 %line, %c', '%id = add i32 %tilebase, %offset',
             '%slot = zext i32 %id to i64',
             '%dest = getelementptr <2 x float>, ptr %out, i64 %slot']
    for col in range(2):
        for row in range(2):
            segment = f'%o{col}_{row}'
            body += [f'{segment}a = insertelement <2 x float> poison, {acc[col][2*row]}, i32 0',
                     f'{segment}b = insertelement <2 x float> {segment}a, {acc[col][2*row+1]}, i32 1',
                     f'{segment} = getelementptr <2 x float>, ptr %dest, i64 {4*col + 64*row}',
                     f'store <2 x float> {segment}b, ptr {segment}, align 8']
    ops = '\n  '.join(body)
    return f"""@a = internal addrspace(3) global [32 x <4 x i32>] undef, align 16
@b = internal addrspace(3) global [32 x <4 x i32>] undef, align 16
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare void @{COPY}(ptr addrspace(3), ptr addrspace(1))
declare void @llvm.nvvm.cp.async.commit.group()
declare void @llvm.nvvm.cp.async.wait.group(i32 immarg)
declare void @llvm.nvvm.bar.warp.sync(i32)
declare {FRAGMENT} @{LOAD}.b16.p3(ptr addrspace(3))
declare {FRAGMENT} @{LOAD}.trans.b16.p3(ptr addrspace(3))
declare {RESULT} @{MMA}(i32, i32, i32, i32, i32, i32, float, float, float, float)
define void @{name}(ptr %out, ptr addrspace(1) %a, ptr addrspace(1) %b) {{
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %tile = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = shl i32 %tile, 5
  %idx = add i32 %base, %t
  %i = zext i32 %idx to i64
  {ops}
  ret void
}}
"""


def reference(a, b, repeats):
    out = array('f')
    for tile in range(0, len(a), 256):
        for r in range(16):
            for c in range(16):
                total = sum(a[tile + 16*r + k] * b[tile + 16*k + c] for k in range(16))
                out.append(repeats * total)
    return out.tobytes()


def run_shape(modules, name, grid, n, rng, *, timing=None):
    if n != grid * THREADS:
        raise ValueError('each staged matrix needs one full warp')
    expected = None
    if timing is None:
        # Small integer dot products and the repeated accumulation are exact.
        values = [[rng.randint(-8, 8) for _ in range(256 * grid)] for _ in range(2)]
        expected = reference(*values, ROUNDS[name])
        inputs = [memoryview(array('f', v)).cast('B').cast('H')[1::2].tobytes() for v in values]
    else:
        inputs = []
        for _ in range(2):
            data = bytearray(rng.randbytes(512 * grid))
            data[1::2] = b'\x3f' * (256 * grid)
            inputs.append(bytes(data))
    return checked_launches(modules, name, grid, inputs, lambda out, *src: [out, *src],
                            expected, timing=timing, words=8, threads=THREADS)
