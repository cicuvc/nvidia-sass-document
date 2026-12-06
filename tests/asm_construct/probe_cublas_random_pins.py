"""Replay partial native cuBLAS sm_120 schedules with independent random stall/SB pins.

Run directly on the RTX 5090 with CUDA_ROOT pointing to CUDA 13.4. Use --help
for deterministic single-seed replay. A rejected mask is reported separately
from an incorrect solution, a timeout, or a wrong GPU result.
"""
import argparse
import ctypes as C
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from multiprocessing import get_context
import os
from pathlib import Path
import random
import re
import signal
import subprocess
import tempfile
import time

from probe_cublas_bf16_schedule import SYMBOL as BF16, capture_module
from probe_cublas_gemm_schedule import ELF, LIBRARY, PTR, SYMBOL as FP32, allocate, cublas, load_function, run_case
from probe_cublas_tf32_schedule import SYMBOL as TF32
from test_reschedule_cubin import CONTROL, replace_words
from assembler import assemble_flat, schedule_sass, verify_sass
from assembler.runner import _check, _cuda
from sassdbg.cubin import KernelText, load_kernel
from sassdbg.lift import dump_cubin, lift_function, normalize_source


@contextmanager
def blas_context(cuda):
    C.CDLL(str(cuda / 'lib64' / LIBRARY), mode=C.RTLD_GLOBAL)
    blas = C.CDLL(str(cuda / 'lib64/libcublas.so.13.7.0.27'))
    with ExitStack() as stack:
        handle, stream = PTR(), PTR()
        cublas(blas.cublasCreate_v2(C.byref(handle)))
        stack.callback(blas.cublasDestroy_v2, handle)
        _check(_cuda().cuStreamCreate(C.byref(stream), 1))
        stack.callback(_cuda().cuStreamDestroy_v2, stream)
        cublas(blas.cublasSetStream_v2(handle, stream))
        workspace = allocate(stack, 4 << 20)
        cublas(blas.cublasSetWorkspace_v2(handle, workspace, C.c_size_t(4 << 20)))
        yield stack, blas, handle, stream


def extract(cuda, work, kernel):
    if kernel == 'fp32':
        subprocess.run([cuda/'bin/cuobjdump', '-arch', 'sm_120', '-xelf', ELF, cuda/'lib64'/LIBRARY],
                       cwd=work, check=True, stdout=subprocess.DEVNULL)
        return work / ELF
    path = work / f'{kernel}.cubin'
    with blas_context(cuda) as (_, blas, handle, stream):
        if kernel == 'bf16':
            with capture_module(cuda, path, BF16):
                run_case(blas, handle, stream, [('cuBLAS', None)], 11, 11, 11,
                         1, 0, False, 19, bf16_symbol=BF16, batch=17)
        else:
            with capture_module(cuda, path, TF32):
                run_case(blas, handle, stream, [('cuBLAS', None)], 256, 256, 256,
                         1, 0, False, 37, tf32=True, expected_symbol=TF32)
    return path


@dataclass
class Kernel:
    path: Path
    symbol: str
    body: str
    section: KernelText
    count: int

    @classmethod
    def read(cls, path, symbol):
        raw, = [f for f in dump_cubin(str(path)) if f.name == symbol]
        section = load_kernel(str(path), symbol)
        body = '\n'.join(normalize_source(lift_function(raw)).splitlines()[1:-1])
        assert assemble_flat(body) == section.words, 'original lift must round-trip'
        end = max(i for i, inst in enumerate(raw.insts) if inst.text == 'EXIT') + 1
        return cls(path, symbol, body, section, end)


def select_pins(count, percent, seed, field):
    # Separate streams also keep the scoreboard mask fixed when changing only
    # the stall density. The uniforms are shared across densities of one field.
    rng = random.Random(f'{seed}/{field}')
    if percent is None:
        return {rng.randrange(count)}
    return {i for i in range(count) if rng.random() < percent / 100}


def partial_source(kernel, stalls, boards):
    pc = 0

    def bracket(match):
        nonlocal pc
        wr, rd, req, stall, *_ = match[1].split(':')
        fields = (wr, rd, req) if pc in boards else ('?', '?', '?')
        timing = stall if pc in stalls else '?'
        pinned = pc in boards or pc in stalls
        pc += 1
        return ';[' + ':'.join((*fields, timing, '?')) + ']' if pinned else ';'

    source = re.sub(r';\[([^\]\n]+)\]$', bracket, kernel.body, flags=re.MULTILINE)
    assert pc == len(kernel.section.words)
    return source


def checked_image(kernel, explicit, stalls, boards, latency_profile=None):
    verify_sass(explicit, latency_profile=latency_profile)
    words = assemble_flat(explicit)
    changed = 0
    for i, ((lo, hi), (old_lo, old_hi)) in enumerate(zip(words, kernel.section.words, strict=True)):
        diff = hi ^ old_hi
        assert lo == old_lo and not diff & ~CONTROL, f'non-control bits at instruction {i}'
        if i in stalls:
            assert not (diff >> 41 & 15), f'stall pin at instruction {i}'
        if i in boards:
            assert not (diff >> 46 & 0xfff), f'scoreboard pin at instruction {i}'
        if diff and i < kernel.count:
            changed += 1
    assert changed, 'expected a changed control word in the kernel body'
    return replace_words(kernel.path.read_bytes(), kernel.section, words)


def replay(cuda, symbol, original, rebuilt):
    with blas_context(cuda) as (stack, blas, handle, stream):
        versions = [('cuBLAS', None), ('original', load_function(stack, original.read_bytes(), symbol)),
                    ('random pins', load_function(stack, rebuilt.read_bytes(), symbol))]
        bf = symbol == BF16
        tf32 = symbol == TF32
        if bf:
            shapes = ((11, 11, 11), (31, 11, 33))
        elif tf32:
            shapes = ((64, 64, 16), (68, 67, 36))
        else:
            shapes = ((15, 4, 7), (513, 4, 32))
        for i, (m, n, k) in enumerate(shapes):
            run_case(blas, handle, stream, versions, m, n, k, 0.75 if i else 1,
                     -0.5 if i else 0, bool(i), 700+i, bf16_symbol=symbol if bf else None,
                     tf32=tf32, expected_symbol=symbol if tf32 else None,
                     batch=17 if bf else 1)


def check_gpu(cuda, kernel, image, work):
    rebuilt = work / 'random-pins.cubin'
    rebuilt.write_bytes(image)
    child = get_context('spawn').Process(target=replay, args=(cuda, kernel.symbol, kernel.path, rebuilt))
    child.start()
    try:
        child.join(45)
        if child.is_alive():
            raise TimeoutError('GPU replay exceeded 45s')
        if child.exitcode:
            raise RuntimeError(f'GPU replay exited with status {child.exitcode}')
    finally:
        if child.is_alive():
            child.kill()
            child.join()
        child.close()


@contextmanager
def solve_limit(seconds):
    def expired(signum, frame):
        raise TimeoutError(f'solver exceeded {seconds}s')

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def run_mask(cuda, kernel, work, stalls, boards, label, timeout, latency_profile=None):
    label += f' pinned(stall/sb/both)={len(stalls)}/{len(boards)}/{len(stalls & boards)}'
    source = partial_source(kernel, stalls, boards)
    start = time.monotonic()
    try:
        with solve_limit(timeout):
            explicit = schedule_sass(source, latency_profile=latency_profile)
    except ValueError as exc:
        print(f'REJECT {label}: {exc}', flush=True)
        return 'rejected'
    except TimeoutError as exc:
        print(f'TIMEOUT {label}: {exc}', flush=True)
        return 'timeout'

    elapsed = time.monotonic() - start
    try:
        image = checked_image(kernel, explicit, stalls, boards, latency_profile)
        check_gpu(cuda, kernel, image, work)
    except (AssertionError, ValueError, RuntimeError, TimeoutError) as exc:
        print(f'FAIL {label} (solved in {elapsed:.1f}s): {exc}', flush=True)
        return 'failed'
    print(f'PASS {label} (solved in {elapsed:.1f}s)', flush=True)
    return 'passed'


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--single-pair', action='store_true', help='uniformly pick exactly one stall and one scoreboard triple per seed')
    cli.add_argument('--kernel', choices=('fp32', 'bf16', 'tf32', 'both', 'all'),
                     default='both')
    cli.add_argument('--seed', type=int, action='append', help='repeat to test several masks')
    cli.add_argument('--stall-percent', type=int, choices=range(101), metavar='0..100')
    cli.add_argument('--sb-percent', type=int, choices=range(101), metavar='0..100')
    cli.add_argument('--keep-pc', type=int, action='append', help='restrict the sampled pins to these zero-based instruction indices (repeatable)')
    cli.add_argument('--solve-timeout', type=int, default=120, metavar='SECONDS')
    cli.add_argument('--latency-profile', type=Path)
    cli.add_argument('--fp32-cubin', type=Path)
    cli.add_argument('--bf16-cubin', type=Path)
    cli.add_argument('--tf32-cubin', type=Path)
    args = cli.parse_args()
    if (args.stall_percent is None) != (args.sb_percent is None) or args.solve_timeout <= 0:
        cli.error('supply both percentages together and a positive solve timeout')
    densities = [(args.stall_percent, args.sb_percent)] if args.sb_percent is not None else [(1, 1), (5, 5), (20, 20)]
    if args.single_pair:
        if args.sb_percent is not None:
            cli.error('--single-pair and explicit percentages are mutually exclusive')
        densities = [(None, None)]
    cuda = Path(os.environ.get('CUDA_ROOT', '/usr/local/cuda-13.4')).resolve()
    counts = dict(passed=0, rejected=0, timeout=0, failed=0)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        selected = {'fp32': ('fp32',), 'bf16': ('bf16',), 'tf32': ('tf32',),
                    'both': ('fp32', 'bf16'), 'all': ('fp32', 'bf16', 'tf32')}[args.kernel]
        symbols = {'fp32': FP32, 'bf16': BF16, 'tf32': TF32}
        for name in selected:
            symbol = symbols[name]
            path = getattr(args, f'{name}_cubin') or extract(cuda, work, name)
            kernel = Kernel.read(path, symbol)
            if args.keep_pc and not all(0 <= i < kernel.count for i in args.keep_pc):
                cli.error(f'--keep-pc outside {name} kernel body (0..{kernel.count-1})')
            for ps, pb in densities:
                for seed in args.seed or (1, 2, 3):
                    stalls = select_pins(kernel.count, ps, seed, 'stall')
                    boards = select_pins(kernel.count, pb, seed, 'scoreboard')
                    if args.keep_pc:
                        stalls.intersection_update(args.keep_pc)
                        boards.intersection_update(args.keep_pc)
                        if not stalls and not boards:
                            cli.error('--keep-pc did not select any sampled field')
                    rate = 'single-pair' if ps is None else f'p={ps}/{pb}%'
                    label = f'{name} seed={seed} {rate}'
                    result = run_mask(cuda, kernel, work, stalls, boards, label,
                                      args.solve_timeout, args.latency_profile)
                    counts[result] += 1
    print(counts)
    return int(any(counts[k] for k in ('rejected', 'timeout', 'failed')))


if __name__ == '__main__':
    raise SystemExit(main())
