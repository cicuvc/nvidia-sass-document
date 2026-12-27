"""Full CTA reductions, transposed tiles and a shared-memory FP32 GEMM."""
from array import array

from experiments.sm120_schedule.benchmark import THREADS, checked_launches


GRIDS = {
    'warp_dot': (64, 2048, 32768),
    'block_dot': (64, 2048, 32768),
    'transpose32': (64, 1024, 8192),
    'transpose16': (64, 2048, 32768),
    'gemm16k8': (64, 2048, 32768),
}
HEADER = """declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare float @llvm.nvvm.shfl.sync.bfly.f32(i32, float, i32, i32)
declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
declare float @llvm.fma.f32(float, float, float)
"""

INDEX = """%t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %b = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %b, 128
  %id = add i32 %base, %t
  %i = zext i32 %id to i64"""
COORDS = """%r = lshr i32 %t, 4
  %c = and i32 %t, 15
  %tilebase = mul i32 %b, 256
  %cell = add i32 %tilebase, %t
  %slot = zext i32 %cell to i64"""


def dot(name):
    body = []
    for j in range(4):
        for v in ('a', 'b'):
            body.append(f'%{v}{j} = extractelement <4 x float> %{v}vec, i32 {j}')
        body.append(f'%p{j} = call float @llvm.fma.f32(float %a{j}, float %b{j}, float %p{j-1})'
                    if j else '%p0 = fmul float %a0, %b0')
    total = '%p3'
    for step in (1, 2, 4, 8, 16):
        body.extend([f'%v{step} = call float @llvm.nvvm.shfl.sync.bfly.f32('
                     f'i32 -1, float {total}, i32 {step}, i32 31)',
                     f'%s{step} = fadd float {total}, %v{step}'])
        total = f'%s{step}'
    steps = '\n  '.join(body)
    heap = ''
    if name == 'block_dot':
        heap = '@partial = internal addrspace(3) global [4 x float] undef, align 16'
        finish = f"""br i1 %first, label %publish, label %sync
publish:
  %warp = lshr i32 %t, 5
  %q = getelementptr float, ptr addrspace(3) @partial, i32 %warp
  store float {total}, ptr addrspace(3) %q, align 4
  br label %sync
sync:
  call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
  %owner = icmp ult i32 %lane, 4
  br i1 %owner, label %read, label %reduce
read:
  %slot = getelementptr float, ptr addrspace(3) @partial, i32 %lane
  %tmp = load float, ptr addrspace(3) %slot, align 4
  br label %reduce
reduce:
  %v = phi float [0.0, %sync], [%tmp, %read]
  %a = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %v, i32 1, i32 31)
  %h = fadd float %v, %a
  %d = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float %h, i32 2, i32 31)
  %sum = fadd float %h, %d
  %leader = icmp eq i32 %t, 0
  br i1 %leader, label %write, label %exit
write:
  %w = zext i32 %b to i64"""
        total = '%sum'
    else:
        finish = """br i1 %first, label %write, label %exit
write:
  %wid = lshr i32 %id, 5
  %w = zext i32 %wid to i64"""
    return f"""{heap}
define void @{name}(ptr %out, ptr %x, ptr %y) {{
entry:
  {INDEX}
  %px = getelementptr <4 x float>, ptr %x, i64 %i
  %py = getelementptr <4 x float>, ptr %y, i64 %i
  %avec = load <4 x float>, ptr %px, align 16
  %bvec = load <4 x float>, ptr %py, align 16
  {steps}
  %lane = and i32 %id, 31
  %first = icmp eq i32 %lane, 0
  {finish}
  %dst = getelementptr float, ptr %out, i64 %w
  store float {total}, ptr %dst, align 4
  br label %exit
exit:
  ret void
}}
"""


def transpose(side, pre=1, post=1):
    stride = side + 1
    before, after = [], []
    to_shared, to_global = [], []
    count = side * side // THREADS
    for j in range(count):
        row = j * (THREADS // side)
        before += [
            f'%g{j} = getelementptr i32, ptr %px, i64 {j * THREADS}',
            f'%a{j} = load i32, ptr %g{j}, align 4',
            f'%s{j} = getelementptr i32, ptr addrspace(3) %p, i32 {row * stride}',
        ]
        to_shared.append(f'store i32 %a{j}, ptr addrspace(3) %s{j}, align 4')
        after += [
            f'%q{j} = getelementptr i32, ptr addrspace(3) %q, i32 {row}',
            f'%v{j} = load i32, ptr addrspace(3) %q{j}, align 4',
            f'%o{j} = getelementptr i32, ptr %ox, i64 {j * THREADS}',
        ]
        to_global.append(f'store i32 %v{j}, ptr %o{j}, align 4')
        # The input tile and output are disjoint. Keep stores on their
        # original side of the barrier while varying their batch sizes.
        for code, pending, cap in ((before, to_shared, pre), (after, to_global, post)):
            if len(pending) == cap or j + 1 == count:
                code.extend(pending)
                pending.clear()
    into_tile, from_tile = ('\n  '.join(steps) for steps in (before, after))
    return f"""@tile = internal addrspace(3) global [{side * stride} x i32] undef, align 16
define void @transpose{side}(ptr %out, ptr %src) {{
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %b = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %r = lshr i32 %t, {side.bit_length()-1}
  %c = and i32 %t, {side-1}
  %base = mul i32 %b, {side * side}
  %id = add i32 %base, %t
  %slot = zext i32 %id to i64
  %px = getelementptr i32, ptr %src, i64 %slot
  %stride = mul i32 %r, {stride}
  %s = add i32 %stride, %c
  %p = getelementptr i32, ptr addrspace(3) @tile, i32 %s
  {into_tile}
  call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
  %stride2 = mul i32 %c, {stride}
  %st = add i32 %stride2, %r
  %q = getelementptr i32, ptr addrspace(3) @tile, i32 %st
  %ox = getelementptr i32, ptr %out, i64 %slot
  {from_tile}
  ret void
}}
"""


def gemm(width=1):
    body = []
    acc = ['0.0', '0.0']
    for k in range(8):
        for prefix, p, offset in (('a', 'ra', k), ('d', 'ra', 64 + k), ('b', 'cb', 16 * k)):
            addr = f'%p{prefix}{k} = getelementptr float, ptr addrspace(3) %{p}, i32 {offset}'
            if width == 1 or prefix == 'b':
                body.extend([addr, f'%{prefix}{k} = load float, ptr addrspace(3) %p{prefix}{k}, align 4'])
            else:
                # Each row of A is 32 bytes, at a 16-byte aligned tile base.
                # Adjacent k values in B are 64 bytes apart and stay scalar.
                typ = f'<{width} x float>'
                if k % width == 0:
                    body.extend([addr, f'%{prefix}v{k}= load {typ}, ptr addrspace(3) %p{prefix}{k}, '
                                       f'align {4 * width}'])
                body.append(f'%{prefix}{k} = extractelement {typ} %{prefix}v{k - k % width}, '
                            f'i32 {k % width}')
        for j, prefix in enumerate(('a', 'd')):
            name = f'%r{j}_{k}'
            body.append(f'{name} = call float @llvm.fma.f32(float %{prefix}{k}, '
                        f'float %b{k}, float {acc[j]})')
            acc[j] = name
    steps = '\n  '.join(body)
    return f"""@tile = internal addrspace(3) global [256 x float] undef, align 16
define void @gemm16k8(ptr %out, ptr %x, ptr %y) {{
entry:
  {INDEX}
  {COORDS}
  %px = getelementptr float, ptr %x, i64 %i
  %py = getelementptr float, ptr %y, i64 %i
  %va = load float, ptr %px, align 4
  %vb = load float, ptr %py, align 4
  %sa = getelementptr float, ptr addrspace(3) @tile, i32 %t
  %sb = getelementptr float, ptr addrspace(3) %sa, i32 128
  store float %va, ptr addrspace(3) %sa, align 4
  store float %vb, ptr addrspace(3) %sb, align 4
  call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
  %row = mul i32 %r, 8
  %col = add i32 %c, 128
  %ra = getelementptr float, ptr addrspace(3) @tile, i32 %row
  %cb = getelementptr float, ptr addrspace(3) @tile, i32 %col
  {steps}
  %o0 = getelementptr float, ptr %out, i64 %slot
  %o1 = getelementptr float, ptr %o0, i64 128
  store float {acc[0]}, ptr %o0, align 4
  store float {acc[1]}, ptr %o1, align 4
  ret void
}}
"""


TRANSPOSE = {'transpose16': 16, 'transpose32': 32}
STORE_BATCHES = {'initial': (1, 1), 'loads': (8, 1), 'reads': (1, 8), 'both': (8, 8),
                 'two': (2, 2), 'four': (4, 4)}
LOAD_WIDTHS = {'scalar': 1, 'pair': 2, 'quad': 4}


def variants(name):
    if name in TRANSPOSE:
        return {k: HEADER + transpose(TRANSPOSE[name], *dims) for k, dims in STORE_BATCHES.items()}
    if name == 'gemm16k8':
        return {k: HEADER + gemm(width) for k, width in LOAD_WIDTHS.items()}
    raise ValueError(name)


def source(name):
    if name in TRANSPOSE:
        body = transpose(TRANSPOSE[name])
    elif name in ('warp_dot', 'block_dot'):
        body = dot(name)
    elif name == 'gemm16k8':
        body = gemm()
    else:
        raise ValueError(name)
    return HEADER + body


def reference(name, grid, inputs):
    # Positive integer data keep all products and partial sums exactly representable.
    if name in TRANSPOSE:
        side = TRANSPOSE[name]
        x = memoryview(inputs[0]).cast('I')
        return array('I', (x[m*side*side+c*side+r] for m in range(grid)
                           for r in range(side) for c in range(side))).tobytes()
    x, y = (memoryview(buf).cast('f') for buf in inputs)
    if name.endswith('_dot'):
        width = 128 if name == 'warp_dot' else 512
        return array('f', (sum(x[j]*y[j] for j in range(i, i+width))
                           for i in range(0, len(x), width))).tobytes()
    return array('f', (sum(x[m*128+r*8+k] * y[m*128+k*16+c] for k in range(8))
                       for m in range(grid) for r in range(16) for c in range(16))).tobytes()


def run_shape(modules, name, grid, n, rng, *, timing=None):
    if n != grid * THREADS or THREADS != 128:
        raise ValueError('tiles require full 128-thread CTAs')
    active = None
    if name in TRANSPOSE:
        words = TRANSPOSE[name] ** 2 // THREADS
        inputs = [rng.randbytes(4 * words * n)]
    else:
        count, words = n, 2
        if name.endswith('_dot'):
            count, words = 4 * n, 1
            active = n // 32 if name == 'warp_dot' else grid
        if timing is None:
            inputs = [array('f', (rng.randint(1, 8) for _ in range(count))).tobytes()
                      for _ in range(2)]
        else:
            inputs = [bytearray(rng.randbytes(4 * count)) for _ in range(2)]
            for buf in inputs:
                buf[3::4] = b'\x3f' * count
    expected = None if timing else reference(name, grid, inputs)
    return checked_launches(modules, name, grid, inputs, lambda out, *src: [out, *src],
                            expected, timing=timing, words=words, active=active)
