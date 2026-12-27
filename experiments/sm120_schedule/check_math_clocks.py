"""Compare two sm_120 RAW policies between inline SASS device timestamps."""
from argparse import ArgumentParser
from collections import defaultdict
import ctypes as C
import gzip
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
import shutil
from statistics import median
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_kernel
from experiments.sm120_schedule import refine
from experiments.sm120_schedule.benchmark import GUARD, TUNED, metrics
from sassllvm import compile_ir
from sassllvm.compiler import find_llc
from sassllvm.render import attach_controls


def exchange_source(name, op, length, pad):
    # Lane-distinct inputs and a serial chain of reduction -> peer reads.
    # Each step uses the previous local value and its XOR partner.
    steps = []
    if pad:
        steps.append('call void asm sideeffect "' + 'NOP; ' * pad + '", ""()')
    steps += ['%t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()',
              '%lane = uitofp i32 %t to float', '%base = fadd float %x, %lane',
              '%u = bitcast float %base to i32', '%v = bitcast float %y to i32',
              'call void asm sideeffect "IADD RZ, PT, $0, $1;", "r,r"(i32 %u, i32 %v)',
              '%t0 = call i64 asm sideeffect "CS2R $0, SR_CLOCKLO;", "=l"()']
    a, b = '%base', '%y'
    for j in range(length):
        expr = (f'fadd float {a}, {b}' if op == 'sum'
                else f'call float @llvm.maxnum.f32(float {a}, float {b})')
        a, b = f'%q{j}', f'%p{j}'
        steps += [f'{a} = {expr}',
                  f'{b} = call float @llvm.nvvm.shfl.sync.bfly.f32(i32 -1, float {a}, i32 {1 << (j % 5)}, i32 31)']
    body = '\n  '.join(steps)
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare float @llvm.maxnum.f32(float, float)
declare float @llvm.nvvm.shfl.sync.bfly.f32(i32, float, i32, i32)
define void @{name}(ptr %out, float %x, float %y) denormal_fpenv(float: preservesign) {{
entry:
  {body}
  %r = bitcast float {b} to i32
  call void asm sideeffect "MOV RZ,$0;", "r"(i32 %r)
  %t1 = call i64 asm sideeffect "CS2R $0, SR_CLOCKLO;", "=l"()
  %i = zext i32 %t to i64
  %dst = getelementptr i32, ptr %out, i64 128
  %laneout = getelementptr i32, ptr %dst, i64 %i
  %start = getelementptr i64, ptr %out, i64 %i
  %end = getelementptr i64, ptr %start, i64 32
  store i64 %t0, ptr %start, align 8
  store i64 %t1, ptr %end, align 8
  store i32 %r, ptr %laneout, align 4
  ret void
}}
"""


def exchange_images(name, case, dump_dir, *, text):
    result = compile_ir(text, schedule_mode='tuned')
    tuned = result.machine
    tuned.verify_schedule(latency_profile=TUNED)
    slots = tuned.instructions
    case['clocks'] = [i.id for i in slots if i.mnemonic == 'CS2R']
    start, stop = case['clocks']
    sites = [i.id - 1 for i in slots if i.mnemonic == 'SHFL']
    controls = [i.complete_controls() for i in slots]
    first = 'FADD.FTZ' if case['op'] == 'sum' else 'FMNMX.FTZ'
    if len(sites) != case['length']:
        raise AssertionError(f'{name}: unexpected number of SHFL sites')
    for pc in sites:
        a, b = slots[pc:pc+2]
        if (not start < pc < stop - 1 or a.opcode != first or b.opcode != 'SHFL.BFLY'
                or a.slots['Rd'] != b.slots['Ra'] or controls[pc].stall != 5 or controls[pc+1].req_bits):
            raise AssertionError(f'{name}: unexpected pair or wait at i{pc}')
        controls[pc].stall = 8
    prior = tuned._with_controls(controls)
    prior.verify_schedule(latency_profile=TUNED)
    plain = re.sub(r';\[[^\]\n]+\]', ';', result.sass)
    case['ir_sha256'] = sha256(text.encode()).hexdigest()
    case['direct'] = {}
    images = {}
    if dump_dir:
        (dump_dir / f'{name}.ll').write_text(text)
    for key, machine in [('llvm_prior', prior), ('llvm_tuned', tuned)]:
        sass = attach_controls(plain, machine)
        built = assemble_kernel(sass, arch='sm120', strict_deps=True)
        for pc, ((lo, hi), (ref, high)) in enumerate(zip(built.encoded, tuned.encode(), strict=True)):
            expected = ((8 ^ 5) << 41) if machine is prior and pc in sites else 0
            if lo != ref or (hi ^ high) != expected:
                raise AssertionError(f'{name}: unexpected change at i{pc}')
        if machine is tuned and built.code != result.cubin:
            raise AssertionError(f'{name}: the tuned cubin changed during reassembly')
        images[key] = built.code
        case['direct'][key] = dict(
            sha256=sha256(built.code).hexdigest(), instructions=len(slots),
            **metrics(machine, prior, (0, len(slots))))
        if dump_dir:
            (dump_dir / f'{name}.{key}.sass').write_text(sass)
    return images


def source(name, op, length, pad):
    steps = []
    if pad:
        steps.append('call void asm sideeffect "' + 'NOP; ' * pad + '", ""()')
    steps += ['%u = bitcast float %x to i32', '%v = bitcast float %y to i32',
              'call void asm sideeffect "IADD RZ, PT, $0, $1;", "r,r"(i32 %u, i32 %v)',
              '%t0 = call i64 asm sideeffect "CS2R $0, SR_CLOCKLO;", "=l"()']
    value = '%x'
    for j in range(length):
        instruction = f'fdiv float {value}, %y' if op == 'div' else f'call float @llvm.sqrt.f32(float {value})'
        value = f'%q{j}'
        steps.append(f'{value} = {instruction}')
    body = '\n  '.join(steps)
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare float @llvm.sqrt.f32(float)
define void @{name}(ptr %out, float %x, float %y) {{
entry:
  {body}
  %r = bitcast float {value} to i32
  call void asm sideeffect "MOV RZ,$0;", "r"(i32 %r)
  %t1 = call i64 asm sideeffect "CS2R $0, SR_CLOCKLO;", "=l"()
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %i = zext i32 %t to i64
  %p0 = getelementptr i64, ptr %out, i64 %i
  %p1 = getelementptr i64, ptr %p0, i64 32
  %dst = getelementptr i32, ptr %out, i64 128
  %p2 = getelementptr i32, ptr %dst, i64 %i
  store i64 %t0, ptr %p0, align 8
  store i64 %t1, ptr %p1, align 8
  store i32 %r, ptr %p2, align 4
  ret void
}}
"""


def sample(images, name, op, length, repeats, seed):
    modules = {key: CudaModule(cubin) for key, cubin in images.items()}
    sqrtf = C.CDLL('libm.so.6').sqrtf
    sqrtf.argtypes, sqrtf.restype = [C.c_float], C.c_float
    allocator = modules['llvm_prior']
    # Two i64 clocks and one FP32 result per lane.
    size = 32 * (8 + 8 + 4)
    ptr = allocator.devmem_alloc(size + 2 * len(GUARD))
    poison = GUARD + b'\xad' * size + GUARD
    counts = {key: [] for key in modules}
    rng = Random(seed)
    keys = list(modules)
    try:
        for i in range(-2, repeats):
            x = C.c_float(rng.uniform(.7, 1.3)).value
            y = C.c_float(rng.uniform(.985, 1.015)).value
            if op in ('sum', 'max'):
                a = [C.c_float(x + lane).value for lane in range(32)]
                b = [y] * 32
                for j in range(length):
                    a = [C.c_float(u + v).value if op == 'sum' else max(u, v)
                         for u, v in zip(a, b, strict=True)]
                    b = [a[lane ^ (1 << (j % 5))] for lane in range(32)]
                expected = struct.pack('<32f', *b)
            else:
                result = x
                for _ in range(length):
                    result = C.c_float(result / y).value if op == 'div' else sqrtf(result)
                expected = struct.pack('<f', result) * 32
            args = [ptr + len(GUARD), struct.pack('<f', x), struct.pack('<f', y)]
            rng.shuffle(keys)
            for key in [*keys, *reversed(keys)]:
                mod = modules[key]
                mod.device_write(ptr, poison)
                mod.launch(name, grid=(1,), block=(32,), args=args)
                mod.synchronize()
                raw = mod.device_read(ptr, len(poison))
                out = raw[len(GUARD):-len(GUARD)]
                if not raw.startswith(GUARD) or not raw.endswith(GUARD) or out[512:] != expected:
                    raise AssertionError(f'{name} {key} wrong output or corrupted guard')
                start, end = (struct.unpack_from('<32Q', out, j) for j in (0, 256))
                if len(set(start)) != 1 or len(set(end)) != 1 or end[0] <= start[0]:
                    raise AssertionError(f'{name} {key} invalid warp clock samples')
                if i >= 0:
                    counts[key].append(end[0] - start[0])
    finally:
        allocator.devmem_free(ptr)
    return allocator.device_name, counts


def summarize(report):
    samples = defaultdict(list)
    positions = defaultdict(set)
    for case in report['cases'].values():
        key = case['op'], case['length']
        positions[key].add(case['clocks'][0] % 8)
        old, new = (case['samples'][k] for k in ('llvm_prior', 'llvm_tuned'))
        if len(old) != 2 * report['reps'] or len(old) != len(new):
            raise ValueError('unexpected sample count')
        for j in range(0, len(old), 2):
            samples[key].append(((old[j] + old[j+1]) / 2, (new[j] + new[j+1]) / 2))
    titles = ('W8', 'W5') if report.get('family') == 'exchange' else ('prior', 'math')
    left, right = titles
    print(f'| method | chain | alignments | pairs | {left} cycles | {right} cycles | {right}/{left} |')
    print('| --- | ---: | ---: | ---: | ---: | ---: | ---: |')
    for key, rows in sorted(samples.items()):
        old, new = zip(*rows, strict=True)
        ratio = median(b / a for a, b in rows)
        print(f'| {key[0]} | {key[1]} | {len(positions[key])} | {len(rows)} | '
              f'{median(old):g} | {median(new):g} | {ratio:.4f} |')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--family', choices=['math', 'exchange'], default='math')
    parser.add_argument('--lengths', type=int, nargs='+', default=[1, 8, 16])
    parser.add_argument('--pads', type=int, nargs='+', default=list(range(8)))
    parser.add_argument('--seed', type=int, default=317)
    parser.add_argument('--reps', type=int, default=17)
    parser.add_argument('--dump-dir', type=Path)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--static-only', action='store_true')
    parser.add_argument('--summarize', type=Path)
    args = parser.parse_args()
    if args.summarize:
        raw = args.summarize.read_bytes()
        summarize(json.loads(gzip.decompress(raw) if args.summarize.suffix == '.gz' else raw))
        return
    if min(args.lengths) < 1 or min(args.pads) < 0 or args.reps < 1:
        parser.error('lengths and repetitions must be positive, padding nonnegative')
    if args.dump_dir:
        args.dump_dir.mkdir(parents=True, exist_ok=True)
    driver = find_llc()
    report = dict(seed=args.seed, reps=args.reps, cases={},
                  driver_sha256=sha256(Path(shutil.which(driver) or driver).read_bytes()).hexdigest(),
                  profiles={p.name: sha256(p.read_bytes()).hexdigest() for p in TUNED})
    ops, make_source, make_images = ('div', 'sqrt'), source, refine.paired_images
    if args.family == 'exchange':
        report['family'] = args.family
        ops, make_source, make_images = ('sum', 'max'), exchange_source, exchange_images
    for pad in args.pads:
        for length in args.lengths:
            for op in ops:
                name = f'{op}clock_{length}_{pad}'
                text = make_source(name, op, length, pad)
                case = dict(op=op, length=length, pad=pad)
                images = make_images(name, case, args.dump_dir, text=text)
                if len(case.get('clocks', ())) != 2 or not case['direct']['llvm_tuned']['changed']:
                    raise AssertionError(f'{name} missing clock or no measured control changes')
                if not args.static_only:
                    report['device'], case['samples'] = sample(images, name, op, length, args.reps, args.seed)
                report['cases'][name] = case
    if args.json:
        raw = (json.dumps(report, indent=2) + '\n').encode()
        args.json.write_bytes(gzip.compress(raw, mtime=0) if args.json.suffix == '.gz' else raw)
    if not args.static_only:
        summarize(report)


if __name__ == '__main__':
    main()
