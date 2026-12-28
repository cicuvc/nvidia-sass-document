"""Check and time direct LLVM → sm_120 cubins against matched CUDA kernels."""

from argparse import ArgumentParser
from array import array
import ctypes as C
from functools import partial
import gzip
from hashlib import sha256
import json
from pathlib import Path
import random
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_kernel
from experiments.sm120_schedule.benchmark import (
    CONTROL_MASK, THREADS, checked_launches, compile_baseline, load_images, metrics,
)
from experiments.sm120_schedule import (
    atomics, collectives, flow, fp64, narrow, packed, refine, rows, staged, tensor, tiles,
)
from sassllvm import compile_ir
from sassllvm.compiler import find_llc


GRIDS = {'vadd': (1024, 131072), 'imad96': (512, 8192, 32768), 'ffma96': (512, 8192, 32768)}


def source(name):
    if name == 'vadd':
        return (ROOT / 'llvm-sass/examples/vadd.ll').read_text()
    fp = name == 'ffma96'
    scalar = 'float' if fp else 'i32'
    intrinsic = 'declare float @llvm.fma.f32(float, float, float)' if fp else ''
    body, acc = [], '%a'
    for j in range(96):
        if fp:
            body.append(f'%v{j} = call float @llvm.fma.f32(float {acc}, float %b, float 0.0625)')
        else:
            body += [f'%m{j} = mul i32 {acc}, %b', f'%v{j} = add i32 %m{j}, %id']
        acc = f'%v{j}'
    steps = '\n  '.join(body)
    return f"""declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
{intrinsic}
define void @{name}(ptr addrspace(1) %out, ptr addrspace(1) %x, ptr addrspace(1) %y, i32 %n) {{
entry:
  %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %block = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %size = call i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
  %base = mul i32 %size, %block
  %id = add i32 %base, %tid
  %active = icmp ult i32 %id, %n
  br i1 %active, label %body, label %done
body:
  %i = zext i32 %id to i64
  %px = getelementptr {scalar}, ptr addrspace(1) %x, i64 %i
  %py = getelementptr {scalar}, ptr addrspace(1) %y, i64 %i
  %po = getelementptr {scalar}, ptr addrspace(1) %out, i64 %i
  %a = load {scalar}, ptr addrspace(1) %px, align 4
  %b = load {scalar}, ptr addrspace(1) %py, align 4
  {steps}
  store {scalar} {acc}, ptr addrspace(1) %po, align 4
  br label %done
done:
  ret void
}}
"""


def core_words(result):
    """Only the backend's named, generated NOPs may be elided in this check."""
    for site, inst, word in zip(result.ids, result.machine.instructions,
                                result.machine.encode(), strict=True):
        if site in result.padding:
            if inst.mnemonic != 'NOP' or inst.guard is not None:
                raise ValueError(f'{site}: unexpected padding instruction')
            continue
        yield site, word


def direct_images(name, text, case, dump_dir, *, snapshot=None):
    case['ir_sha256'] = sha256(text.encode()).hexdigest()
    if dump_dir:
        (dump_dir / f'{name}.ll').write_text(text)
    case['direct'] = {}
    images = {}
    for mode in ('default', 'tuned'):
        version = f'llvm_{mode}'
        result = compile_ir(text, schedule_mode=mode)
        machine = result.machine
        changed = 0
        if mode == 'default':
            baseline = machine
            reference = list(core_words(result))
        else:
            for (site, (lo, hi)), (other, (lo0, hi0)) in zip(core_words(result), reference, strict=True):
                if site != other or lo != lo0 or (hi ^ hi0) & ~CONTROL_MASK:
                    raise ValueError(f'{name}: LLVM schedule changed a non-control bit or ID at {site}')
                changed += hi != hi0
        if name not in tensor.GRIDS and name not in staged.GRIDS and result.padding:
            raise ValueError(f'{name}: unexpected padding outside the tensor suite')
        case['direct'][version] = dict(
            sha256=sha256(result.cubin).hexdigest(), usage=result.allocation.usage,
            instructions=len(machine.instructions),
            **metrics(machine, baseline, (0, len(machine.instructions)), changed=changed),
        )
        if name in tensor.GRIDS or name in staged.GRIDS:
            case['direct'][version]['generated_nops'] = len(result.padding)
        images[version] = result.cubin
        if snapshot is not None and mode == 'tuned':
            snapshot[name] = dict(ir_sha256=case['ir_sha256'], sass=result.sass,
                                  metadata=case['direct'][version])
        if dump_dir:
            (dump_dir / f'{name}.{mode}.sass').write_text(result.sass)
    return images


def save_tuned(report, snapshot, path):
    """Keep the direct LLVM source hash, explicit SASS and original cubin hash together."""
    saved = dict(version=1, target='sm120', suite=report.get('suite', 'direct'), cases=snapshot,
                 driver_sha256=report['driver_sha256'], latency_sha256=report['latency_sha256'])
    path.write_bytes(gzip.compress(json.dumps(saved).encode(), mtime=0))


def include_prior(report, direct, path):
    """Reassemble a trusted earlier build without re-running any compiler passes."""
    saved = json.loads(gzip.decompress(path.read_bytes()))
    if saved.get('version') != 1 or saved.get('target') != 'sm120':
        raise ValueError('expected an sm120 LLVM snapshot')
    if saved.get('suite') != report.get('suite', 'direct'):
        raise ValueError('the previous report must use the same benchmark suite')
    report['prior_driver_sha256'] = saved['driver_sha256']
    report['prior_latency_sha256'] = saved['latency_sha256']
    for name, images in direct.items():
        case = report['cases'][name]
        old = saved['cases'].get(name)
        if old is None or old.get('ir_sha256') != case['ir_sha256']:
            raise ValueError(f'{name}: missing or mismatched LLVM input in previous report')
        prior = old['metadata']
        image = assemble_kernel(old['sass'], arch='sm120', strict_deps=True)
        if sha256(image.code).hexdigest() != prior['sha256']:
            raise ValueError(f'{name}: previous cubin hash mismatch')
        case['direct']['llvm_prior'] = prior
        images['llvm_prior'] = image.code


def tile_images(name, case, dump_dir):
    """Vary IR load width or store grouping while keeping tuned scheduling fixed."""
    case['direct'] = {}
    images = {}
    for key, text in tiles.variants(name).items():
        result = compile_ir(text, schedule_mode='tuned')
        case['direct'][key] = dict(
            sha256=sha256(result.cubin).hexdigest(), usage=result.allocation.usage,
            ir_sha256=sha256(text.encode()).hexdigest(), instructions=len(result.ids),
        )
        images[key] = result.cubin
        if dump_dir:
            (dump_dir / f'{name}.{key}.ll').write_text(text)
            (dump_dir / f'{name}.{key}.sass').write_text(result.sass)
    print(name, *(f'{k}=R{v["usage"]["R"]}' for k, v in case['direct'].items()), flush=True)
    return images


def reference(name, data, n):
    fmt = 'I' if name == 'imad96' else 'f'
    x, y = (memoryview(d).cast(fmt) for d in data)
    if name == 'ffma96':
        fmaf = C.CDLL('libm.so.6').fmaf
        fmaf.argtypes, fmaf.restype = [C.c_float] * 3, C.c_float
    out = array(fmt)
    for i in range(n):
        a, b = x[i], y[i]
        if name == 'vadd':
            a += b
        elif name == 'imad96':
            for _ in range(96):
                a = (a * b + i) & 0xffffffff
        else:
            for _ in range(96):
                a = fmaf(a, b, 0.0625)
        out.append(a)
    return out.tobytes()


def run_shape(modules, name, grid, n, rng, *, timing=None):
    count = grid * THREADS
    data = [bytearray(rng.randbytes(4 * count)) for _ in range(2)]
    if name != 'imad96':
        # Positive finite operands. Keep FFMA multiplier in [1, 1+2^-7).
        for values in data:
            values[3::4] = b'\x3f' * count
        if name == 'ffma96':
            data[1][2::4] = b'\x80' * count
    else:
        # Avoid converging to a constant mod 2^32 with an even multiplier.
        data[1][::4] = data[1][::4].translate(bytes(i | 1 for i in range(256)))
    expected = None if timing else reference(name, data, n)
    return checked_launches(modules, name, grid, data, lambda out, x, y: [out, x, y, n],
                            expected, active=n, timing=timing)


def main():
    parser = ArgumentParser(description=__doc__)
    full_cta = dict(atomics=atomics, collectives=collectives, fp64=fp64, packed=packed, refine=refine,
                    rows=rows, staged=staged, tensor=tensor, tiles=tiles)
    tile_suites = {'transpose_order': tiles.TRANSPOSE, 'gemm_width': ('gemm16k8',)}
    timing_suites = {'math_pairs': ('refine', refine), 'narrow_loads': ('packed', narrow)}
    parser.add_argument('--suite', choices=['direct', 'flow', *timing_suites, *tile_suites, *full_cta],
                        default='direct')
    parser.add_argument('--cases', nargs='+', choices=(
        *GRIDS, *flow.SHAPES, *(k for s in full_cta.values() for k in s.GRIDS)))
    parser.add_argument('--counter-layout', choices=['shared', 'private'],
                        help='time atomic probes on shared or per-image global workspaces')
    parser.add_argument('--replicas', action='store_true',
                        help='repeat identical native and tuned LLVM images as noise controls')
    parser.add_argument('--pairs', type=int, default=11)
    parser.add_argument('--batch', type=int, default=12)
    parser.add_argument('--seed', type=int, default=317)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--dump-dir', type=Path, help='write physical controls, LLVM IR and direct SASS')
    parser.add_argument('--save-tuned', type=Path, help='save direct tuned SASS as a gzip JSON snapshot')
    parser.add_argument('--prior-tuned', type=Path,
                        help='compare an earlier trusted snapshot written by --save-tuned')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--static-only', action='store_true')
    mode.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    tile_probe = args.suite in tile_suites
    if args.prior_tuned or args.save_tuned:
        if tile_probe or args.suite in timing_suites:
            parser.error('snapshots require ordinary LLVM variants')
        paths = [p.resolve() for p in (args.prior_tuned, args.save_tuned, args.json) if p]
        if len(paths) != len(set(paths)):
            parser.error('use distinct paths for snapshots and reports')
    baseline = 'tiles' if tile_probe else args.suite
    if args.suite in timing_suites:
        baseline, probe = timing_suites[args.suite]
    if args.counter_layout and args.suite != 'atomics':
        parser.error('--counter-layout is only used by the atomics suite')
    if args.dump_dir:
        args.dump_dir.mkdir(parents=True, exist_ok=True)
    if args.suite == 'flow':
        shapes, ir, run = flow.SHAPES, flow.source, flow.run_shape
        checks = {name: flow.checks(name) for name in shapes}
    elif baseline in full_cta:
        suite = full_cta[baseline]
        ir, run = suite.source, suite.run_shape
        threads = getattr(suite, 'THREADS', THREADS)
        grids = probe.GRIDS if args.suite in timing_suites else suite.GRIDS
        shapes = {k: [(g, g * threads) for g in sizes] for k, sizes in grids.items()}
        if tile_probe:
            shapes = {k: shapes[k] for k in tile_suites[args.suite]}
        checks = {k: [(g, g * threads) for g in (1, 3, 17)] for k in shapes}
    else:
        ir, run = source, run_shape
        shapes = {k: [(g, g * THREADS - 37) for g in grids] for k, grids in GRIDS.items()}
        checks = {k: [(4, n) for n in (0, 1, 127, 128, 195, 511, 512)] for k in shapes}
    selected = args.cases or list(shapes)
    if not set(selected) <= shapes.keys():
        parser.error(f'--suite {args.suite} supports {", ".join(shapes)}')
    variants = ['tuned'] if tile_probe else ['auto', 'tuned']
    if baseline == 'refine' or (baseline == 'fp64' and set(selected) != {fp64.FMA}):
        variants = []
    flags = ('--ftz=true',) if baseline == 'rows' else ()
    images, report = compile_baseline(HERE / f'{baseline}.cu', selected, variants, args.dump_dir,
                                      args, nvcc_flags=flags)
    driver = find_llc()
    report['driver_sha256'] = sha256(Path(shutil.which(driver) or driver).read_bytes()).hexdigest()
    if args.suite != 'direct':
        report['suite'] = args.suite
    if args.suite in ('tensor', 'staged'):
        report['padding_policy'] = 'balanced_retry'
    if args.suite == 'staged':
        report['threads'] = staged.THREADS
    if args.suite == 'math_pairs':
        report['latency_sha256'][refine.MATH.name] = sha256(refine.MATH.read_bytes()).hexdigest()
    if args.suite == 'atomics':
        layout = args.counter_layout or 'shared'
        report['counter_layout'] = layout
        run = partial(run, counter_layout=layout)
    if args.replicas:
        repeat = {'transpose_order': 'initial', 'gemm_width': 'scalar'}.get(args.suite, 'llvm_tuned')
        report['replicas'] = {'native_copy': 'native', f'{repeat}_copy': repeat}
        if args.suite == 'math_pairs':
            report['replicas']['llvm_prior_copy'] = 'llvm_prior'
        if args.suite == 'narrow_loads':
            report['replicas']['llvm_default_copy'] = 'llvm_default'
    cases = report['cases']
    direct = {}
    snapshot = {} if args.save_tuned else None
    for name in selected:
        case = cases[name]
        if tile_probe:
            direct[name] = tile_images(name, case, args.dump_dir)
            continue
        if args.suite in timing_suites:
            direct[name] = probe.paired_images(name, case, args.dump_dir)
            continue
        direct[name] = direct_images(name, ir(name), case, args.dump_dir, snapshot=snapshot)
        cuda = (f'{case["entry_words"]} entry/{case["instructions"]} total' if 'entry_words' in case
                else str(case['instructions']))
        print(f'{name:8s} instructions CUDA={cuda} '
              f'LLVM={case["direct"]["llvm_default"]["instructions"]}/'
              f'{case["direct"]["llvm_tuned"]["instructions"]} '
              f'changed controls={case["direct"]["llvm_tuned"]["changed"]}', flush=True)
    if args.prior_tuned:
        include_prior(report, direct, args.prior_tuned)
    if args.save_tuned:
        save_tuned(report, snapshot, args.save_tuned)
    if not args.static_only:
        native = load_images(images, report)
        rng = random.Random(args.seed)
        for name in selected:
            modules = {**native, **{v: CudaModule(image) for v, image in direct[name].items()}}
            for label, original in report.get('replicas', {}).items():
                modules[label] = CudaModule(images[original] if original in images else direct[name][original])
            for grid, n in checks[name]:
                run(modules, name, grid, n, rng)
            if args.verify_only and baseline == 'refine':
                run(modules, name, 1024, 1024 * THREADS, rng)
                refine.check_exponents(modules, name, rng)
            if args.verify_only and baseline == 'fp64':
                fp64.check_exponents(modules, name, rng)
            print(f'{name}: CPU, GPU, guards and replacement witness passed', flush=True)
            if args.verify_only:
                continue
            results = {}
            parameter = 'rounds' if name.endswith('_loop') else 'active'
            for grid, n in shapes[name]:
                values = run(modules, name, grid, n, rng,
                             timing=dict(pairs=args.pairs, batch=args.batch, seed=rng.getrandbits(32)))
                results[str(grid)] = {parameter: n, 'versions': values}
                print(f'{name:8s} {grid:6d} CTAs {values["native"]["median_us"]:7.2f} us',
                      *(f'{k}={v["ratio"]:.3f}x' for k, v in values.items() if k != 'native'),
                      flush=True)
            cases[name]['timings'] = results
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
