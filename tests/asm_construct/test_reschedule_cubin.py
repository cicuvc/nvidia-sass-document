"""Differential sm_120 GPU test of controls synthesized from compiled CUDA kernels.

Prefer the existing cubin / embedded ELF. On a clean checkout the launchprobe
executables and bssy_test.cubin can be regenerated from their tracked .cu files.
Run directly with the sm_120 GPU selected via CUDA_VISIBLE_DEVICES.
"""
import ctypes
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble_flat, import_sass, schedule_sass, verify_sass
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin, lift_function, normalize_source

ROOT = Path(__file__).resolve().parents[2]
CONTROL = ((1 << 20) - 1) << 41  # usched, wr, rd, req, batch/reuse in hi64
GUARD = b'\xf1\x09\xc3\xae' * 8
POISON = b'\x07\xa5\xcc\x7f'


def tool(name):
    return shutil.which(name) or str(Path('/usr/local/cuda/bin') / name)


def fixture(source, work, entry=None):
    if entry:
        # The original multi-entry qmdprobe ELF gives CUDA_ERROR_INVALID_IMAGE
        # even before editing it. Compile only the entry under test.
        image = work / f'{entry}.cubin'
        subprocess.run([tool('nvcc'), '-arch=sm_120', '-O3', '-cubin',
                        '-e', entry, source, '-o', image], check=True)
        return image, 'compiled single-entry fixture'
    cubin = source.with_suffix('.cubin')
    if cubin.exists():
        return cubin, 'existing cubin'
    binary = source.with_suffix('')
    if binary.exists():
        subprocess.run([tool('cuobjdump'), '-xelf', 'all', binary], cwd=work,
                       check=True, stdout=subprocess.DEVNULL)
        # The runtime can also embed an empty device-link ELF.
        images = [p for p in work.glob(f'{source.stem}.*.sm_120.cubin')
                  if dump_cubin(str(p))]
        image, = images
        return image, 'embedded cubin'
    image = work / cubin.name
    subprocess.run([tool('nvcc'), '-O3', '-arch=sm_120', '-cubin', source,
                    '-o', image], check=True)
    return image, 'compiled fixture'


def replace_words(image, section, words):
    assert len(words) == section.n_insts
    text = b''.join(struct.pack('<QQ', *w) for w in words)
    pos = section.file_off
    return image[:pos] + text + image[pos + len(text):]


def rebuild(path, raw, latency_profile=None, *, native_protocol=False):
    image = path.read_bytes()
    section = load_kernel(str(path), raw.name)
    src = normalize_source(lift_function(raw))
    body = '\n'.join(src.splitlines()[1:-1])
    assert assemble_flat(body) == section.words, f'{raw.name}: original round-trip'
    if native_protocol:
        # Extract completion edges before replacing the observed controls.
        waits = import_sass(src, native_protocol=True).completion_waits
        source = body
    else:
        waits = None
        source, count = re.subn(r';\[[^\]\n]+\]$', ';', body, flags=re.MULTILINE)
        assert count == section.n_insts
    explicit = schedule_sass(source, latency_profile=latency_profile, completion_waits=waits)
    verify_sass(explicit, latency_profile=latency_profile, completion_waits=waits)
    new = assemble_flat(explicit)
    changed = []
    for i, ((lo, hi), (old_lo, old_hi)) in enumerate(zip(new, section.words, strict=True)):
        assert lo == old_lo and not ((hi ^ old_hi) & ~CONTROL), (raw.name, hex(16 * i))
        if hi != old_hi:
            changed.append(i)
    # ptxas ends these functions with an unreachable BRA-to-self and NOPs.
    # Count changes in the body separately so padding alone cannot pass.
    last_exit = max(i for i, ins in enumerate(raw.insts) if ins.text == 'EXIT')
    if latency_profile is not None:
        baseline = assemble_flat(schedule_sass(source, completion_waits=waits))
        deltas = [((b >> 41) & 15) - ((a >> 41) & 15)
                  for (_, a), (_, b) in zip(baseline[:last_exit+1], new[:last_exit+1], strict=True)]
        print(f'  versus default through EXIT: {sum(d < 0 for d in deltas)} shorter, '
              f'{sum(d > 0 for d in deltas)} longer stalls, static sum delta {sum(deltas)}')
        try:
            verify_sass(explicit, completion_waits=waits)
        except ValueError as exc:
            print(f'  first default verification difference: {exc}', flush=True)
        else:
            print('  schedule also satisfies default constraints', flush=True)
    body_changes = sum(i <= last_exit for i in changed)
    assert body_changes > 0
    diffs = [a[1] ^ b[1] for a, b in zip(new[:last_exit+1], section.words)]
    fields = [(41, 15), (45, 1), (46, 7), (49, 7), (52, 63), (58, 7)]
    counts = [sum(bool(d & (mask << shift)) for d in diffs) for shift, mask in fields]
    print(f'  {raw.name}: changed {body_changes}/{last_exit + 1} through EXIT, '
          f'{len(changed)}/{len(new)} including padding; '
          f'body stall/yield/wr/rd/req/reuse-batch {counts}', flush=True)
    return replace_words(image, section, new), explicit


def packed(fmt, xs):
    return struct.pack(f'<{len(xs)}{fmt}', *xs)


def bounded_image(path, raw, explicit):
    """Reallocate the default schedule under the converged kernel entry contract."""
    source = import_sass(explicit)
    trial = source.schedule(cfg_scoreboards="bounded")
    trial.verify_schedule()
    words = trial.encode()
    mask = (31 << 41) | (63 << 52)
    old_req = new_req = 0
    for pc, ((lo, hi), (lo2, hi2)) in enumerate(zip(source.encode(), words, strict=True)):
        assert lo == lo2 and not ((hi ^ hi2) & ~mask), (raw.name, pc)
        old_req += ((hi >> 52) & 63).bit_count()
        new_req += ((hi2 >> 52) & 63).bit_count()
    print(f'  {raw.name} CFG req bits {old_req} -> {new_req}', flush=True)
    return replace_words(path.read_bytes(), load_kernel(str(path), raw.name), words)


@dataclass
class Case:
    grid: int
    block: int
    inputs: dict
    args: list
    initial: bytes
    expected: bytes


def vectors(name, rng, addend=1):
    grid, block = (1, 128) if name == 'k' else (5, 128)
    lanes = grid * block
    for n in (0, 1, 31, 32, 33, lanes - 1, lanes):
        x = [rng.randrange(-4096, 4097) / 8 for _ in range(lanes)]
        y = [rng.randrange(-4096, 4097) / 8 for _ in range(lanes)]
        initial = POISON * lanes
        if name == 'dummy2':
            initial = packed('f', x)
            inputs, args = {}, ['out', n]
            result = [a + 1 for a in x[:n]]
        elif name == 'vecadd':
            inputs = {'x': packed('f', x), 'y': packed('f', y)}
            args = ['x', 'y', 'out', n]
            result = [a + b for a, b in zip(x[:n], y[:n])]
        else:
            inputs, args = {'x': packed('f', x)}, ['x', 'out', n]
            result = [2 * a + addend for a in x[:n]]
        yield Case(grid, block, inputs, args, initial, packed('f', result) + initial[4*n:])


def const_loop(rng):
    for start, n in ((0, 0), (17, 1), (31, 33), (0, 64)):
        table = [rng.getrandbits(32) for _ in range(64)]
        initial = POISON * 64
        yield Case(1, 1, {}, [packed('I', table), start, n, 'out'], initial,
                   packed('I', table[start:start+n]) + initial[4*n:])


def fma_chain(rng):
    fmaf = ctypes.CDLL('libm.so.6').fmaf
    fmaf.argtypes = [ctypes.c_float] * 3
    fmaf.restype = ctypes.c_float
    for _ in range(8):
        a = [rng.randrange(-128, 129) / 8 for _ in range(8)]
        # ptxas split the first multiply/add. A power of two in a[0]
        # makes that first product exact for both evaluation orders.
        a[0] = rng.choice([-2.0, -0.5, 1.0, 4.0])
        initial = packed('f', a)
        for _ in range(16):
            for i in range(8):
                a[i] = fmaf(a[i], 1.0001, a[(i + 1) % 8])
        acc = 0.0
        for value in a:
            acc = ctypes.c_float(acc + value).value
        # One thread: x is both the eight-element input and the output.
        yield Case(1, 1, {}, ['out'], initial, packed('f', [acc]) + initial[4:])


def divergence(name, rng):
    grid, block = 5, 128
    lanes = grid * block
    for n in (0, 1, 7, 33):
        values = [rng.randint(-256, 256) for _ in range(lanes)]
        if name == 'diverge_break':
            values, result = [], []
            for lane in range(lanes):
                row = [rng.randint(1, 16) for _ in range(n)]
                stop = lane % (n + 1)
                if stop < n:
                    row[stop] = 0
                values.extend(row)
                result.append(sum(row[:stop]))
        elif name == 'diverge_switch':
            result = [(v+1, 2*v, v-3, -v)[v & 3] for v in values]
        elif name == 'diverge_nested':
            result = [v-100 if v > 100 else v+100 if v > 10 else v for v in values]
        elif name == 'diverge_if':
            result = [3*v+1 if v > 0 else 7*v-5 for v in values]
        else:
            raise ValueError(name)
        yield Case(grid, block, {'x': packed('i', values or [0])}, ['x', 'out', n],
                   POISON * lanes, packed('i', result))


def launch(mod, symbol, c):
    ptrs = {}
    try:
        for key, data in {**c.inputs, 'out': c.initial}.items():
            ptrs[key] = mod.devmem_alloc(len(data) + 2*len(GUARD))
            mod.device_write(ptrs[key], GUARD + data + GUARD)
        args = [ptrs[a] + len(GUARD) if isinstance(a, str) else a for a in c.args]
        mod.launch(symbol, grid=(c.grid,), block=(c.block,), args=args)
        mod.synchronize()
        for key, data in c.inputs.items():
            assert mod.device_read(ptrs[key], len(data) + 2*len(GUARD)) == GUARD + data + GUARD
        return mod.device_read(ptrs['out'], len(c.initial) + 2*len(GUARD))
    finally:
        for ptr in ptrs.values():
            mod.devmem_free(ptr)


def compare(mod, symbol, c, version):
    got = launch(mod, symbol, c)
    expected = GUARD + c.expected + GUARD
    if got != expected:
        off = next(i for i in range(0, len(got), 4) if got[i:i+4] != expected[i:i+4])
        raise AssertionError(f'{symbol} {version}: output word {(off-len(GUARD))//4}, '
                             f'got {got[off:off+4].hex()}, expected {expected[off:off+4].hex()}')
    return got


def main():
    fixtures = [
        ('tests/m2_smoke.cu', ('k',)),
        ('launchprobe/target/vecadd.cu', ('vecadd', 'dummy2')),
        ('launchprobe/target/cbank120_sweep.cu', ('dumpc',)),
        ('launchprobe/target/qmdprobe.cu', ('k_regs64',)),
        ('tests/bssy_test.cu', ('diverge_switch', 'diverge_break', 'diverge_if', 'diverge_nested')),
    ]
    paired = kernels = 0
    with tempfile.TemporaryDirectory() as tmp:
        for relative, names in fixtures:
            entry = '_Z8k_regs64Pf' if names == ('k_regs64',) else None
            path, origin = fixture(ROOT / relative, Path(tmp), entry)
            raw_funcs = dump_cubin(str(path))
            original = CudaModule(path.read_bytes())
            print(f'{original.device_name} | {path.name} ({origin})', flush=True)
            for name in names:
                f, = [f for f in raw_funcs if f.name == name or f.name.startswith(f'_Z{len(name)}{name}')]
                image, explicit = rebuild(path, f)
                scheduled = CudaModule(image)
                bounded = CudaModule(bounded_image(path, f, explicit))
                rng = random.Random(317)
                if name.startswith('diverge_'):
                    cases = divergence(name, rng)
                elif name == 'dumpc':
                    cases = const_loop(rng)
                elif name == 'k_regs64':
                    cases = fma_chain(rng)
                else:
                    cases = vectors(name, rng)
                for i, c in enumerate(cases):
                    baseline = compare(original, f.name, c, f'original case {i}')
                    observed = compare(scheduled, f.name, c, f'rescheduled case {i}')
                    assert observed == baseline
                    trial = compare(bounded, f.name, c, f'bounded CFG case {i}')
                    assert trial == baseline
                    paired += 1
                kernels += 1
                if name == 'k':
                    # Confirm the driver executes the replaced native text in this ELF.
                    # Change only the FFMA addend from 1.0 to 2.0 in a third image.
                    assert explicit.count('0f3f800000;') == 1
                    marked = assemble_flat(explicit.replace('0f3f800000;', '0f40000000;'))
                    witness = CudaModule(replace_words(image, load_kernel(str(path), f.name), marked))
                    c = list(vectors('k', random.Random(317), addend=2))[-1]
                    compare(witness, f.name, c, 'FFMA addend witness')
    print(f'PASS: {kernels} kernels, {paired} original/conservative/bounded launch triples and native-text witness')


if __name__ == '__main__':
    main()
