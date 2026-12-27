"""FP32 divide and square root versus CUDA round-to-nearest kernels with helper calls."""
from array import array
import ctypes as C
from hashlib import sha256
import re
import struct

from assembler import assemble_kernel, import_sass
from experiments.sm120_schedule.benchmark import (
    CONTROL_MASK, MATH, PRIMARY, THREADS, checked_launches, metrics,
)
from sassllvm import compile_ir
from sassllvm.render import attach_controls


GRIDS = {name: (64, 2048, 32768) for name in ('fdiv32', 'sqrt32', 'fdiv32x8', 'sqrt32x8')}


def source(name):
    divide = name.startswith('fdiv')
    args = ', ptr %y' if divide else ''
    body = []
    if divide:
        body += ['%py = getelementptr float, ptr %y, i64 %i', '%b = load float, ptr %py, align 4']
    value = '%a'
    for j in range(8 if name.endswith('x8') else 1):
        op = f'fdiv float {value}, %b' if divide else f'call float @llvm.sqrt.f32(float {value})'
        body.append(f'%v{j} = {op}')
        value = f'%v{j}'
    steps = '\n  '.join(body)
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare float @llvm.sqrt.f32(float)
define void @{name}(ptr %out, ptr %x{args}) {{
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %block = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %block, 128
  %id = add i32 %base, %t
  %i = zext i32 %id to i64
  %px = getelementptr float, ptr %x, i64 %i
  %a = load float, ptr %px, align 4
  {steps}
  %dst = getelementptr float, ptr %out, i64 %i
  store float {value}, ptr %dst, align 4
  ret void
}}
"""


def reference(name, inputs):
    x, *y = [memoryview(data).cast('f') for data in inputs]
    out = array('f')
    sqrtf = C.CDLL('libm.so.6').sqrtf
    sqrtf.argtypes, sqrtf.restype = [C.c_float], C.c_float
    for i, value in enumerate(x):
        for _ in range(8 if name.endswith('x8') else 1):
            value = C.c_float(value / y[0][i]).value if y else sqrtf(value)
        out.append(value)
    return out.tobytes()


def paired_images(name, case, dump_dir, *, text=None):
    """Reschedule one physical LLVM kernel before and after adding the math rules."""
    if text is None:
        text = source(name)
    result = compile_ir(text, schedule_mode='tuned')
    plain = re.sub(r';\[[^\]\n]+\]', ';', result.sass)
    raw = import_sass(plain)
    case['ir_sha256'] = sha256(text.encode()).hexdigest()
    case['direct'] = {}
    images = {}
    if dump_dir:
        (dump_dir / f'{name}.ll').write_text(text)
    for label, profile in [('llvm_prior', PRIMARY), ('llvm_tuned', (*PRIMARY, MATH))]:
        machine = raw.schedule(cfg_scoreboards='grouped', reuse='balanced', latency_profile=profile)
        machine.verify_schedule(latency_profile=profile)
        sass = attach_controls(plain, machine)
        built = assemble_kernel(sass, arch='sm120', strict_deps=True)
        if built.encoded != machine.encode():
            raise AssertionError(f'{name} {label} changed at assembly')
        if label == 'llvm_prior':
            baseline = machine
        clocks = [i.id for i in machine.instructions if i.mnemonic == 'CS2R']
        if clocks:
            start, stop = clocks
            case['clocks'] = clocks
            for pc, (a, b) in enumerate(zip(baseline.instructions, machine.instructions, strict=True)):
                if a.controls == b.controls:
                    continue
                if (not start < pc < stop or a.controls['stall'] != 6
                        or dict(a.controls, stall=5) != b.controls):
                    raise AssertionError(f'{name}: unexpected control change at i{pc}')
        for other, candidate in zip(baseline.encode(), built.encoded, strict=True):
            if other[0] != candidate[0] or (other[1] ^ candidate[1]) & ~CONTROL_MASK:
                raise AssertionError(f'{name} changed non-control bits')
        images[label] = built.code
        if dump_dir:
            (dump_dir / f'{name}.{label}.sass').write_text(sass)
        case['direct'][label] = dict(
            sha256=sha256(built.code).hexdigest(), usage=result.allocation.usage,
            instructions=len(built.encoded), **metrics(machine, baseline, (0, len(built.encoded))),
        )
    if result.cubin not in images.values():
        raise AssertionError(f'{name} neither control policy reproduced the direct compiler')
    print(name, *(f'{k}={v["stalls"]} stall cycles' for k, v in case['direct'].items()), flush=True)
    return images


def check_exponents(modules, name, rng, grid=1024):
    """Mix fast and slow path magnitudes, with both signs for division."""
    n = grid * THREADS
    divide = name.startswith('fdiv')
    inputs = []
    for _ in range(2 if divide else 1):
        words = array('I')
        for j in range(n):
            value = ((rng.randrange(255) if j % 3 else 127) << 23) | rng.getrandbits(23)
            if divide:
                value = (value or 1) | rng.getrandbits(1) << 31
            words.append(value)
        inputs.append(words.tobytes())
    expected = reference(name, inputs)
    checked_launches(modules, name, grid, inputs, lambda out, *src: [out, *src], expected, timing=None)


def run_shape(modules, name, grid, n, rng, *, timing=None):
    if n != grid * THREADS or THREADS != 128:
        raise ValueError('refinement comparisons require full 128-thread CTAs')
    inputs = [bytearray(rng.randbytes(4 * n)) for _ in range(2 if name.startswith('fdiv') else 1)]
    for data in inputs:
        data[3::4] = b'\x3f' * n
    expected = None
    if timing is None:
        values = (0, 0x80000000, 1, 0x7fffff, 0x800000, 0x800001, 0x3f800000, 0x7f7fffff)
        for j, value in enumerate(values):
            struct.pack_into('<I', inputs[0], 4*j, value)
            if len(inputs) > 1:
                struct.pack_into('<f', inputs[1], 4*j, 2.0)
        if len(inputs) > 1:
            pairs = ((1, 1), (0x800000, 0x7fffff), (0x7f7fffff, 0x7f7fffff),
                     (0x3f800000, 1), (0x3f800000, 0x7f7fffff),
                     (0xbf800000, 0x40400000), (0x3f800000, 0xc0400000))
            for j, (x, y) in enumerate(pairs, len(values)):
                struct.pack_into('<I', inputs[0], 4*j, x)
                struct.pack_into('<I', inputs[1], 4*j, y)
        expected = reference(name, inputs)
    return checked_launches(modules, name, grid, inputs, lambda out, *src: [out, *src],
                            expected, timing=timing)
