"""Check and time synthesized controls on otherwise unchanged sm_120 CUDA kernels."""

from argparse import ArgumentParser
from array import array
from contextlib import ExitStack
import ctypes as C
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_flat, import_sass
from assembler.arch import ARCHES
from assembler.runner import _check, _cuda
from assembler.sass_schedule import _bracket
from experiments.sm120_schedule.timing import paired_timings
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin, lift_function, normalize_source


THREADS, PLANES = 128, 16
GUARD = b'\x97\x03\xa9\x14' * 16
CONTROL_MASK = ((1 << 20) - 1) << 41  # bits 105 through 124 in hi64
PROFILE = ROOT / 'assembler/latencies/sm120.raw-gap-rules.json'
PAIRS = ROOT / 'assembler/latencies/sm120.scalar-pairs.json'
KERNEL = ROOT / 'assembler/latencies/sm120.kernel-pairs.json'
MATH = ROOT / 'assembler/latencies/sm120.math-pairs.json'
PRIMARY = (PROFILE, PAIRS, KERNEL)
TUNED = (*PRIMARY, MATH)
VARIANTS = {
    'auto': {},
    'bounded': dict(cfg_scoreboards='bounded'),
    'grouped': dict(cfg_scoreboards='grouped'),
    'existing': dict(cfg_scoreboards='bounded', reuse=True, latency_profile=PROFILE),
    'all_reuse': dict(cfg_scoreboards='grouped', reuse=True, latency_profile=TUNED),
    'scalar': dict(cfg_scoreboards='grouped', reuse='balanced', latency_profile=[PROFILE, PAIRS]),
    'tuned': dict(cfg_scoreboards='grouped', reuse='balanced', latency_profile=TUNED),
}
# (CTAs, loop trips) for the two shapes. Each CTA has four warps.
SHAPES = {
    'imad_chain': ((64, 512), (1024, 256)),
    'mix_chain': ((64, 512), (1024, 256)),
    'fma_chain': ((64, 512), (1024, 256)),
    'fma_ilp': ((64, 512), (1024, 256)),
    'load_burst': ((512, 1), (8192, 1)),
    'load_loop': ((64, 128), (1024, 16)),
    'warp_shuffle': ((64, 256), (1024, 128)),
    'cta_exchange': ((64, 128), (1024, 64)),
}


def reference(name, grid, rounds, data):
    """Independent CPU oracle for the small validation grids."""
    n = grid * THREADS
    mask = 0xffffffff
    src = memoryview(data).cast('I')
    values = list(src[:n])
    if name.startswith('load_'):
        sums = [sum(src[(i // THREADS) * PLANES * THREADS + i % THREADS + j * THREADS]
                    for j in range(PLANES)) & mask for i in range(n)]
        if name == 'load_burst':
            values = sums
        else:
            values = [sum(sums[(i + r * THREADS) % n] for r in range(rounds)) & mask
                      for i in range(n)]  # power-of-two grid
    elif name.startswith('fma_'):
        fmaf = C.CDLL('libm.so.6').fmaf
        fmaf.argtypes, fmaf.restype = [C.c_float] * 3, C.c_float
        chains = 8 if name == 'fma_ilp' else 1
        for i, x in enumerate(values):
            bits = 0
            for j in range(chains):
                a = ((x >> (3*j)) & 1023) + 1
                for _ in range(rounds * (32 // chains)):
                    a = fmaf(a, 0.9999, j+1)
                bits ^= struct.unpack('<I', struct.pack('<f', a))[0]
            values[i] = bits
    elif name in ('warp_shuffle', 'cta_exchange'):
        steps = (1, 2, 4, 8, 16) if name == 'warp_shuffle' else (69,)
        for _ in range(rounds):
            for j in steps:
                values = [(2 * values[i ^ j] + x + i) & mask for i, x in enumerate(values)]
    elif name == 'imad_chain':
        for i, x in enumerate(values):
            mul = x | 1
            for _ in range(32 * rounds):
                x = (x * mul + i) & mask
            values[i] = x
    elif name == 'mix_chain':
        for i, x in enumerate(values):
            for _ in range(16 * rounds):
                x = ((((x << 13) | (x >> 19)) ^ src[i]) * 1664525 + i) & mask
            values[i] = x
    else:
        raise ValueError(name)
    return array('I', values).tobytes()


def metrics(function, baseline, loop, *, changed=None):
    cs = [i.controls for i in function.instructions]

    def total(key, start=0, end=None):
        return sum(c[key] if key != 'req_bits' else len(c[key]) for c in cs[start:end])

    if changed is None:
        changed = sum(a.controls != b.controls for a, b in zip(
            function.instructions, baseline.instructions, strict=True))
    return dict(changed=changed, stalls=total('stall'), req=total('req_bits'),
                reuse=sum(bool(c['batch_t']) for c in cs),
                wr=sum(c['wr_sb'] != 7 for c in cs), rd=sum(c['rd_sb'] != 7 for c in cs),
                loop_stalls=total('stall', *loop), loop_req=total('req_bits', *loop))


def rebuild(path, cases, variants, dump_dir):
    """Lift and validate every word, then replace only controls through the final EXIT."""
    image = bytearray(path.read_bytes())
    # CUDA 13.1 images can execute the embedded Mercury version on newer drivers.
    # Request native SASS identically for every arm, including the reference.
    flags, = struct.unpack_from('<I', image, 0x30)
    sass_flags = ARCHES['sm120'].elf_flags
    if flags not in (0x06007802, sass_flags):
        raise ValueError(f'unexpected sm_120 ELF flags {flags:#x}')
    struct.pack_into('<I', image, 0x30, sass_flags)
    images = {key: bytearray(image) for key in ('native', *variants, 'witness')}
    stats = {}
    for raw in dump_cubin(str(path)):
        if raw.name not in cases:
            continue
        section = load_kernel(str(path), raw.name)
        source = normalize_source(lift_function(raw))
        original = import_sass(source)
        if original.encode() != section.words:
            raise ValueError(f'{raw.name}: native round trip failed')
        if not variants:
            # Native-only comparisons can call helpers after the entry's EXIT.
            # Retain all words so CALL/RET targets, padding and witness sites
            # stay at their exact original offsets.
            body = source[source.index('\n')+1:source.rindex('\n}')]
            baseline = fresh = original
            size = len(original.instructions)
            loop = (0, size)
        else:
            # Leave the unreachable compiler-generated BRA-to-self and padding alone.
            end = source.index('\n', source.rindex('EXIT;'))
            body = source[source.index('\n')+1:end]
            baseline = import_sass(body)
            source = re.sub(r';\[[^\]\n]+\]', ';', body)
            fresh = import_sass(source)
            size = len(fresh.instructions)
            if any(i.controls for i in fresh.instructions) or baseline.encode() != section.words[:size]:
                raise ValueError(f'{raw.name}: control erasure or baseline truncation failed')
            if (raw.insts[size - 1].text != 'EXIT' or size >= len(raw.insts)
                    or not raw.insts[size].text.startswith('BRA ')):
                raise ValueError(f'{raw.name}: unexpected padding')
            loops = [(e.target, i.id + 1) for i in fresh.instructions for e in i.edges
                     if e.target is not None and e.target <= i.id]
            loop, = loops or [(0, size)]
        functions = {'native': baseline}
        for key in variants:
            options = VARIANTS[key]
            trial = fresh.schedule(**options)
            trial.verify_schedule(latency_profile=options.get('latency_profile'))
            functions[key] = trial
            for pc, ((lo, hi), (old_lo, old_hi)) in enumerate(
                    zip(trial.encode(), section.words[:size], strict=True)):
                if lo != old_lo or ((hi ^ old_hi) & ~CONTROL_MASK):
                    raise ValueError(f'{raw.name}: changed a non-control bit at i{pc}')
                struct.pack_into('<QQ', images[key], section.file_off + 16*pc, lo, hi)
        stats[raw.name] = dict(instructions=size, loop=loop,
                               versions={k: metrics(f, baseline, loop) for k, f in functions.items()})
        if not variants:
            stats[raw.name]['entry_words'] = next(
                i.id + 1 for i in original.instructions if i.mnemonic == 'EXIT')
        # A separate image changes only each output STG data register to RZ.
        # Its all-zero output proves the driver actually runs the replaced text.
        marked, count = re.subn(r'(STG\.E(?:\.64|\.128)? [^;]+, )(?:R\d+|\{R\d+(?:,R\d+){1,3}\});',
                                r'\1RZ;', body)
        stores = {inst.id for inst in fresh.instructions if inst.mnemonic == 'STG'}
        if not stores or count != len(stores):
            raise ValueError(f'{raw.name}: unsupported or missing output store')
        for pc, (new, old) in enumerate(zip(assemble_flat(marked), section.words[:size], strict=True)):
            if pc in stores:
                if new == old or new != (old[0] | (0xff << 32), old[1]):
                    raise ValueError(f'{raw.name}: unexpected STG witness delta at i{pc}')
                struct.pack_into('<QQ', images['witness'], section.file_off + 16*pc, *new)
            elif new != old:
                raise ValueError(f'{raw.name}: unexpected non-store witness delta at i{pc}')
        if dump_dir:
            with (dump_dir / f'{raw.name}.tsv').open('w') as file:
                print('id', 'sass', *functions, sep='\t', file=file)
                for pc in range(size):
                    print(pc, raw.insts[pc].text,
                          *(_bracket(f.instructions[pc].complete_controls()) for f in functions.values()),
                          sep='\t', file=file)
    if set(stats) != set(cases):
        raise ValueError(f'missing kernels {set(cases) - stats.keys()}')
    return {k: bytes(v) for k, v in images.items()}, stats


def compare(actual, expected, label):
    if actual != expected:
        offset = next(i for i in range(0, len(expected), 4) if actual[i:i+4] != expected[i:i+4])
        word = (offset - len(GUARD)) // 4
        raise AssertionError(f'{label} word {word}, got {actual[offset:offset+4].hex()}, '
                             f'expected {expected[offset:offset+4].hex()}')


def run_shape(modules, name, grid, rounds, rng, *, timing=None):
    count = grid * THREADS
    data = rng.randbytes(4 * count * (PLANES if name.startswith('load_') else 1))
    expected = None if timing else reference(name, grid, rounds, data)
    return checked_launches(modules, name, grid, [data], lambda out, src: [src, out, rounds],
                            expected, timing=timing)


def checked_launches(modules, name, grid, inputs, args, expected, *, timing, active=None,
                     words=1, workspace='readonly', threads=THREADS, validate_reference=None):
    """Check per-thread records and optionally validate the native reference numerically."""
    if workspace not in ('readonly', 'restored', 'private'):
        raise ValueError(f'unknown input workspace {workspace!r}')
    private_inputs = workspace == 'private'
    out_size = 4 * words * grid * threads
    written = out_size if active is None else 4 * words * active
    if not 0 <= written <= out_size or (expected is not None and len(expected) != written):
        raise ValueError(f'{name}: invalid expected output size')
    tail = b'\xad' * (out_size - written)
    native = modules['native']
    with ExitStack() as stack:
        def allocate(payload):
            ptr = native.devmem_alloc(len(payload) + 2 * len(GUARD))
            stack.callback(native.devmem_free, ptr)
            native.device_write(ptr, GUARD + payload + GUARD)
            return ptr + len(GUARD)

        # Atomic probes restore their operands. Small validation grids keep
        # separate buffers. Timings can compare the same physical addresses
        # on one stream after checking each candidate's restoration in turn.
        shared = [] if private_inputs else [allocate(data) for data in inputs]
        buffers = {}

        def check_inputs(sources, label):
            for src, data in zip(sources, inputs, strict=True):
                compare(native.device_read(src - len(GUARD), len(data) + 2 * len(GUARD)),
                        GUARD + data + GUARD, f'{name} {label} input')

        launchers, outputs = {}, {}

        def check_output(key):
            nonlocal expected
            got = native.device_read(outputs[key] - len(GUARD), out_size + 2 * len(GUARD))
            if expected is None:
                if validate_reference is not None and key != 'native':
                    raise ValueError('the native image must establish the timing reference')
                expected = got[len(GUARD):len(GUARD)+written]
                if validate_reference is not None:
                    validate_reference(expected)
            gold = bytes(written) if key == 'witness' else expected
            compare(got, GUARD + gold + tail + GUARD, f'{name} {grid} CTAs {key}')

        for key, mod in modules.items():
            if key == 'witness' and timing:
                continue
            sources = shared
            if private_inputs:
                buffers[key] = sources = [allocate(data) for data in inputs]
            outputs[key] = allocate(b'\xad' * out_size)
            launch = partial(mod.launch, name, grid=(grid,), block=(threads,),
                             args=args(outputs[key], *sources))
            launch()
            native.synchronize()
            check_output(key)
            if workspace != 'readonly':
                check_inputs(sources, key)
            launchers[key] = lambda stream, launch=launch: launch(stream=stream)
        result = None
        if timing:
            result = paired_timings(launchers, **timing)
            for key in launchers:
                check_output(key)
            for key, sources in buffers.items():
                check_inputs(sources, key)
        if not private_inputs:
            check_inputs(shared, 'shared')
        return result


def compile_baseline(source, cases, variants, dump_dir, args, *, nvcc_flags=()):
    nvcc = shutil.which('nvcc') or '/usr/local/cuda/bin/nvcc'
    version = subprocess.check_output([nvcc, '--version'], text=True).splitlines()[-2]
    print(version, flush=True)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'native.cubin'
        subprocess.run([nvcc, '-O3', '-arch=sm_120', *nvcc_flags, '-cubin', source, '-o', path],
                       check=True)
        original_flags, = struct.unpack_from('<I', path.read_bytes(), 0x30)
        images, stats = rebuild(path, cases, variants, dump_dir)
    report = dict(nvcc=version, seed=args.seed, pairs=args.pairs, batch=args.batch, cases=stats,
                  native_source_sha256=sha256(source.read_bytes()).hexdigest(),
                  latency_sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in TUNED},
                  original_flags=hex(original_flags), launch_flags=hex(ARCHES['sm120'].elf_flags),
                  sha256={key: sha256(image).hexdigest() for key, image in images.items()})
    if nvcc_flags:
        report['nvcc_flags'] = list(nvcc_flags)
    return images, report


def load_images(images, report):
    modules = {key: CudaModule(image) for key, image in images.items()}
    version_num = C.c_int()
    _check(_cuda().cuDriverGetVersion(C.byref(version_num)))
    report.update(device=modules['native'].device_name, driver_api=version_num.value)
    print(report['device'], flush=True)
    return modules


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--cases', nargs='+', choices=SHAPES, default=list(SHAPES))
    parser.add_argument('--variants', nargs='+', choices=VARIANTS, default=list(VARIANTS))
    parser.add_argument('--replicas', action='store_true',
                        help='load identical native and selected tuned cubins twice as noise controls')
    parser.add_argument('--pairs', type=int, default=11)
    parser.add_argument('--batch', type=int, default=12)
    parser.add_argument('--seed', type=int, default=317)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--dump-dir', type=Path, help='write per-PC comparison tables')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--static-only', action='store_true')
    mode.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    if args.dump_dir:
        args.dump_dir.mkdir(parents=True, exist_ok=True)
    images, report = compile_baseline(HERE / 'probes.cu', args.cases, args.variants, args.dump_dir, args)
    if args.replicas:
        report['replicas'] = {f'{k}_copy': k for k in ('native', 'tuned') if k in images}
    stats = report['cases']
    for name in args.cases:
        values = stats[name]['versions']
        print(f'{name:14s} stalls/req', *(f'{k}={v["loop_stalls"]}/{v["loop_req"]}'
                                        for k, v in values.items()), flush=True)
    if not args.static_only:
        modules = load_images(images, report)
        for label, original in report.get('replicas', {}).items():
            modules[label] = CudaModule(images[original])
        rng = random.Random(args.seed)
        for name in args.cases:
            for rounds in (0, 1, 7):
                run_shape(modules, name, 4, rounds, rng)
        print('CPU oracles, guards, native and replacement witnesses passed', flush=True)
        if not args.verify_only:
            for name in args.cases:
                results = {}
                for grid, rounds in SHAPES[name]:
                    values = run_shape(modules, name, grid, rounds, rng,
                                       timing=dict(pairs=args.pairs, batch=args.batch,
                                                   seed=rng.getrandbits(32)))
                    results[str(grid)] = dict(rounds=rounds, versions=values)
                    print(f'{name:14s} {grid:4d} CTAs {values["native"]["median_us"]:7.2f} us',
                          *(f'{k}={v["ratio"]:.3f}x' for k, v in values.items() if k != 'native'),
                          flush=True)
                stats[name]['timings'] = results
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
