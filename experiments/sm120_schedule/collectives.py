"""Multi-CTA full-warp reductions and a shared-memory permutation."""
from array import array
from pathlib import Path

from experiments.sm120_schedule.benchmark import THREADS, checked_launches

ROOT = Path(__file__).resolve().parents[2]
GRIDS = {
    'warp_sum': (512, 8192, 32768),
    'warp_chain': (64, 1024, 8192),
    'reverse_block': (512, 8192, 32768),
}
ROUNDS = {'warp_sum': 1, 'warp_chain': 64}


def source(name):
    if name == 'reverse_block':
        return (ROOT / 'llvm-sass/examples/shared.ll').read_text()
    # The one-CTA example uses threadIdx.x for both buffers. Include the
    # block offset here so each CTA has its own tile even on the large grid.
    steps = []
    acc = '%x'
    for i, mask in enumerate((1, 2, 4, 8, 16) * ROUNDS[name]):
        steps.append(f'%s{i} = call float @llvm.nvvm.shfl.sync.bfly.f32('
                     f'i32 -1, float {acc}, i32 {mask}, i32 31)')
        steps.append(f'%a{i} = fadd float {acc}, %s{i}')
        acc = f'%a{i}'
        if (i + 1) % 40 == 0:
            # Undo 40 butterfly doublings, then reintroduce lane variation.
            steps.append(f'%scaled{i} = fmul float {acc}, 0x3D70000000000000')
            steps.append(f'%next{i} = fadd float %scaled{i}, %x')
            acc = f'%next{i}'
    body = '\n  '.join(steps)
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare float @llvm.nvvm.shfl.sync.bfly.f32(i32, float, i32, i32)

define void @{name}(ptr %out, ptr %src) {{
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %block = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %block, {THREADS}
  %id = add i32 %base, %tid
  %i = zext i32 %id to i64
  %p = getelementptr float, ptr %src, i64 %i
  %x = load float, ptr %p, align 4
  {body}
  %q = getelementptr float, ptr %out, i64 %i
  store float {acc}, ptr %q, align 4
  ret void
}}
"""


def reference(name, src):
    if name == 'reverse_block':
        x = memoryview(src).cast('I')
        values = array('I', ((x[i ^ 127] + ((i ^ 127) % THREADS)) & 0xffffffff for i in range(len(x))))
    else:
        # Round to f32 after each stage, matching the exact butterfly tree.
        x = values = memoryview(src).cast('f')
        for step, mask in enumerate((1, 2, 4, 8, 16) * ROUNDS[name]):
            values = array('f', (v + values[i ^ mask] for i, v in enumerate(values)))
            if (step + 1) % 40 == 0:
                values = array('f', (v * 2**-40 + x[i] for i, v in enumerate(values)))
    return values.tobytes()


def run_shape(modules, name, grid, n, rng, *, timing=None):
    if n != grid * THREADS or THREADS != 128:
        raise ValueError('collectives require full 128-thread CTAs')
    data = bytearray(rng.randbytes(4 * n))
    if name in ROUNDS:
        data[3::4] = b'\x3f' * n
    expected = None if timing else reference(name, data)
    return checked_launches(modules, name, grid, [data], lambda out, src: [out, src],
                            expected, timing=timing)
