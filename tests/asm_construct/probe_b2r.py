"""Probe sm80/sm120 CTA barriers. Run with --raw FILE for per-lane JSONL.

The optional --writes cases each run in a fresh process because R2B can
invalidate the CUDA context. Use CUDA_VISIBLE_DEVICES to select the GPU.
"""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble  # noqa: E402
from assembler.runner import reset_context  # noqa: E402


def kernel(ops, threads, arch="sm120"):
    src = "#fn probe(out<8>) {\n"
    if arch == "sm80":
        # GA100 uses the inline constant-bank parameter at byte offset 0x160.
        src += """ MOV R2, 4;[7:7:{}:6:0]
 S2R R0, SR_TID.X;[1:7:{}:5:1]
 IMAD.WIDE.U32 {R4,R5}, R0, R2, c[0x0][0x160];[7:7:{1}:8:1]
"""
    else:
        src += """ LDC.64 {R2,R3}, #param(out);[0:7:{}:1:0]
 S2R R0, SR_TID.X;[1:7:{}:5:1]
 IMAD.WIDE.U32 {R4,R5}, R0, 4, {R2,R3};[7:7:{0,1}:8:1]
"""
    src += """ SHF.R.U32.HI R1, RZ, 5, R0;[7:7:{}:8:1]
"""
    names = []
    for op in ops:
        if isinstance(op, tuple):
            name, read, _ = op
            # The read writes R6. Wait for its result, then for STG to
            # release R6 before the next snapshot.
            src += f" {read};[0:7:{{}}:8:1]\n"
            offset = len(names) * threads * 4
            src += f" STG.E [{{R4,R5}}+{offset}], R6;[7:1:{{0}}:8:1]\n"
            src += " NOP;[7:7:{1}:8:1]\n"
            names.append(name)
        elif op.startswith(("#def_label", "#pragma")) or op.endswith("]"):
            src += f" {op}\n"
        else:
            src += f" {op};[7:7:{{}}:13:1]\n"
    src += " EXIT;[7:7:{}:5:1]\n}"
    code = assemble(src, arch=arch, strict_deps=True)
    if arch == "sm80":
        # Driver 535 reads the legacy barrier count in sh_flags[24:20].
        # Reserve all 16 for this single-entry probe, including B2R-only IDs.
        code = bytearray(code)
        shoff = struct.unpack_from('<Q', code, 40)[0]
        stride, count = struct.unpack_from('<HH', code, 58)
        for i in range(count):
            pos = shoff + i * stride + 8
            flags = struct.unpack_from('<Q', code, pos)[0]
            if flags & 4:  # SHF_EXECINSTR
                struct.pack_into('<Q', code, pos, (flags & ~(31 << 20)) | (16 << 20))
    return bytes(code)


def measure(case, threads, ops, repeat, raw, arch):
    reads = [op for op in ops if isinstance(op, tuple)]
    mod = CudaModule(kernel(ops, threads, arch))
    size = len(reads) * threads * 4
    buf = mod.devmem_alloc(size)
    summary = []
    for i in range(repeat):
        mod.device_write(buf, b'\xcd' * size)
        mod.launch('probe', grid=(1,), block=(threads,), args=[buf])
        mod.synchronize()
        data = mod.device_read(buf, size)
        for j, (name, _, expected) in enumerate(reads):
            row = struct.unpack_from(f'<{threads}I', data, j * threads * 4)
            if raw:
                print(json.dumps(dict(device=mod.device_name, case=case, trial=i,
                                      read=name, lanes=row)), file=raw)
            for tid, value in enumerate(row):
                want = expected[tid // 32] if isinstance(expected, list) else expected
                if want is not None and value != want:
                    raise AssertionError(f'{case} trial {i} {name} tid {tid}: '
                                         f'{value:08x} != {want:08x}')
            if not i:
                summary.append(f'{name}=' + '/'.join(f'{x:08x}' for x in sorted(set(row))))
    mod.devmem_free(buf)
    print(case, *summary, flush=True)


def state(mode, count, accumulator, arrived):
    # Empirical for live, warp-aligned counts. count=0 means implicit.
    return (0x80000000 | mode << 28 | (count // 32) << 20
            | accumulator << 8 | arrived)


def series(bar, order):
    sync = f"BAR.SYNC {bar ^ 1}"
    count = len(order) * 32
    ops = []
    for i in range(len(order) + 1):
        if i:
            ops += [f"ISETP.EQ.AND P0, PT, R1, {order[i-1]}, PT",
                    f"@P0 BAR.ARV {bar}, {count}"]
        value = state(0, count, i * 32, i) if 0 < i < len(order) else 0
        ops += [sync, (f'b{i}', f'B2R R6, {bar}', value),
                (f'w{i}', 'B2R.WARP R6', count), sync]
    return ops


def result(value):
    return [('warp', 'B2R.WARP R6', value & 0x7ff),
            ('result', 'B2R.RESULT R6, P2', value),
            ('pred', 'SEL R6, RZ, 1, !P2', int(bool(value)))]


def blocking(mode, ntrue, threads=128, explicit=True, tail_first=False):
    # Delay one warp so it can observe the others blocked inside BAR.
    # This is a timing window. A missed window fails the lane checks.
    observer = 0 if tail_first else (threads - 1) // 32
    arrived = (threads - 1) // 32
    active = threads - min(32, threads - 32 * observer)
    count = threads if explicit else 0
    if mode == 'SYNC':
        bar = f'BAR.SYNC 3, {count}'
        acc = active
        value = threads
    else:
        bar = f'BAR.RED.{mode} 3, {count}, P0'
        acc = min(ntrue, active)
        if mode == 'AND':
            acc = active - acc
        value = dict(POPC=ntrue, OR=int(ntrue > 0) * 0xffffffff,
                     AND=int(ntrue == threads) * 0xffffffff)[mode]
    mid = [0] * (arrived + 1)
    mid[observer] = state(['SYNC', 'POPC', 'AND', 'OR'].index(mode), count, acc, arrived)
    return [f'ISETP.LT.AND P0, PT, R0, {ntrue}, PT',
            f'ISETP.EQ.AND P1, PT, R1, {observer}, PT',
            f'@!P1 {bar}', *(['NOP'] * 128), ('during', 'B2R R6, 3', mid),
            f'@P1 {bar}', ('after', 'B2R R6, 3', 0), *result(value)]


def cases():
    yield 'entry', 128, [('empty', 'B2R R6, 3', 0), *result(0), 'BAR.SYNC 3']
    for bar in range(16):
        yield f'arv-{bar}', 128, series(bar, (2, 0, 3, 1))
    for warps in (2, 3, 8):
        yield f'arv-{warps}w', warps * 32, series(3, range(warps))
    yield 'reuse', 128, series(3, range(4)) * 2
    # One warp contributes to two barriers before either completes.
    yield 'two-live', 128, [
        'ISETP.EQ.AND P1, PT, R1, 0, PT', '@P1 BAR.ARV 3, 128',
        '@P1 BAR.ARV 5, 128', 'BAR.SYNC 2',
        ('a', 'B2R R6, 3', 0x80402001), ('b', 'B2R R6, 5', 0x80402001),
        'BAR.SYNC 2', '@!P1 BAR.ARV 3, 128', 'BAR.SYNC 2',
        ('a-done', 'B2R R6, 3', 0), ('b-live', 'B2R R6, 5', 0x80402001),
        'BAR.SYNC 2', '@!P1 BAR.ARV 5, 128', 'BAR.SYNC 2',
        ('b-done', 'B2R R6, 5', 0)]
    yield 'tail-first', 37, blocking('SYNC', 0, 37, False, True)
    for mode in ('SYNC', 'POPC', 'AND', 'OR'):
        for n in ([0] if mode == 'SYNC' else [0, 2, 17, 96, 128]):
            yield f'{mode}-{n}', 128, blocking(mode, n)
        yield f'{mode}-implicit', 128, blocking(mode, 17, explicit=False)
    yield 'max-cta', 1024, blocking('POPC', 1024, 1024)
    # Order nonblocking SCAN arrivals, reading the prefix before the
    # auxiliary sync overwrites the warp result.
    ops = []
    for step, i in enumerate((2, 0, 3, 1)):
        prefix = step * 32
        values = [prefix if k == i else (128 if prefix else 0) for k in range(4)]
        ops += [f'ISETP.EQ.AND P1, PT, R1, {i}, PT', '@P1 BAR.SCAN 3, 128, PT',
                (f'prefix{i}', 'B2R.WARP R6', values),
                (f'result{i}', 'B2R.RESULT R6', values),
                'BAR.SYNC 2', (f'scan{i}', 'B2R R6, 3',
                               state(1, 128, prefix + 32, prefix // 32 + 1)
                               if prefix < 96 else 0)]
        ops.append('BAR.SYNC 2')
    yield 'scan', 128, ops


def split_cases():
    """sm120 only. These intentionally diverge around CTA barrier instructions."""
    for k in (1, 5, 16, 31):
        masks = [f'ISETP.LT.AND P0, PT, R0, {k}, PT',
                 'ISETP.LT.AND P1, PT, R0, 32, !P0',
                 'ISETP.EQ.AND P2, PT, R1, 1, PT', 'BAR.SYNC 2']
        for mode, name in enumerate(('ARV', 'SCAN')):
            for branched in (False, True):
                bar = f'BAR.{name} 3, 96' + (', PT' if mode else '')
                ops = masks.copy()
                for i, acc in enumerate((k, 32)):
                    if branched:
                        ops += [f'BSSY B0, #label(join{i})',
                                f'@!P{i} BRA #label(sync{i})', bar,
                                f'#def_label(sync{i})', 'BSYNC B0', f'#def_label(join{i})']
                    else:
                        ops.append(f'@P{i} {bar}')
                    ops += ['BAR.SYNC 2', (f'group{i}', 'B2R R6, 3',
                                          state(mode, 96, acc, i + 1)), 'BAR.SYNC 2']
                # W1 contributes the third arrival. W2 only observes.
                ops += [f'@P2 {bar}', 'BAR.SYNC 2', ('done', 'B2R R6, 3', 0)]
                form = 'branch' if branched else 'guard'
                yield f'{name}-{form}-{k}', 96, ops

        # W0 executes one static ARV twice, without a BSYNC in between.
        # W1 and W2 skip the site and wait for W0 at barrier 2.
        split = masks + ['ISETP.GE.AND P3, PT, R0, 32, PT',
                         'BSSY B0, #label(join)', '@P3 BRA #label(sync)',
                         '@P0 BRA #label(site)', 'NOP', '#def_label(site)']
        join = ['#def_label(sync)', 'BSYNC B0', '#def_label(join)']
        yield f'ARV-same-pc-{k}', 96, [
            *split, 'BAR.ARV 3, 96', *join,
            'BAR.SYNC 2', ('both', 'B2R R6, 3', 0x80302002),
            'BAR.SYNC 2', '@P2 BAR.ARV 3, 96', 'BAR.SYNC 2', ('done', 'B2R R6, 3', 0)]

        # At blocking SYNC, the fall-through lanes stall first. W1 reads
        # then releases them, and repeats for the taken lanes. W0 reaches
        # these reads only after both releases. Delay is a timing assumption.
        ops = split + ['BAR.SYNC 3, 64'] + join
        for i, lanes in enumerate((32 - k, k)):
            ops += ['NOP'] * (128 if i == 0 else 256)
            ops += [(f'blocked{i}', 'B2R R6, 3', [0, state(0, 64, lanes, 1)]),
                    '@P2 BAR.ARV 3, 64']
        ops += ['BAR.SYNC 2', ('done', 'B2R R6, 3', 0)]
        yield f'SYNC-same-pc-{k}', 64, ops

        # A uniform execution group with only a subset predicated on.
        for count in (64, 0):
            bar = f'BAR.SYNC 3, {count}'
            ops = masks.copy()
            for i, lanes in enumerate((k, 32 - k)):
                ops += [f'@P{i} {bar}', *(['NOP'] * 128),
                        (f'blocked{i}', 'B2R R6, 3', [0, state(0, count, lanes, 1)]),
                        f'@P2 {bar}', (f'after{i}', 'B2R R6, 3', 0),
                        (f'result{i}', 'B2R.RESULT R6', 32 + lanes), 'BAR.SYNC 2']
            yield f'SYNC-guard-{count}-{k}', 64, ops


def return_cases():
    """Separate the sender's result from the warp completing an arrival."""
    for mode, bar, live, early, final in (
            ('ARV', 'BAR.ARV 3, 64', 0x80202001, [13, 13], [13, 37]),
            ('SCAN', 'BAR.SCAN 3, 64, !P1', 0x90201301, [0, 13], [0, 19])):
        # W0 arrives first. Delay W1 past that arrival and W0 past W1's
        # completion. The two B2R 3 reads check both timing assumptions.
        yield f'return-{mode}', 37, [
            'ISETP.EQ.AND P0, PT, R1, 0, PT', 'ISETP.LT.AND P1, PT, R0, 13, PT',
            'BAR.RED.POPC 2, 64, P1', '@P0 ' + bar,
            '@P0 BRA #label(early)', *(['NOP'] * 32), '#def_label(early)',
            ('live', 'B2R R6, 3', live), ('w0', 'B2R.WARP R6', early),
            ('r0', 'B2R.RESULT R6', early), '@P0 BRA #label(first)',
            *(['NOP'] * 64), bar, '#def_label(first)',
            '@!P0 BRA #label(done)', *(['NOP'] * 220), '#def_label(done)',
            ('idle', 'B2R R6, 3', 0), ('w1', 'B2R.WARP R6', final),
            ('r1', 'B2R.RESULT R6', final)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arch', choices=['sm80', 'sm120'], default='sm120')
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--raw', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--split', action='store_true',
                      help='run divergent sm120 cases only (use a process timeout)')
    mode.add_argument('--returns', action='store_true',
                      help='run sm120 ARV and SCAN result retention controls')
    parser.add_argument('--writes', action='store_true')
    parser.add_argument('--child', choices=['R2B', 'R2B.WARP', '@!PT R2B'], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if (args.split or args.returns) and (args.arch != 'sm120' or args.writes):
        parser.error('--split and --returns are standalone sm120 read probes')
    if args.repeat < 1:
        parser.error('--repeat must be positive')
    if args.child:
        ops = ['BAR.SYNC 0', 'MOV32I R7, 0', f'{args.child} 0, R7',
               ('bar', 'B2R R6, 0', None), ('warp', 'B2R.WARP R6', None)]
        try:
            measure(args.child, 32, ops, 1, None, args.arch)
        except RuntimeError as exc:
            if 'CUDA error 715 ' not in str(exc):
                raise
            print(args.child, exc)
        return
    with args.raw.open('w') if args.raw else nullcontext() as raw:
        selected = split_cases if args.split else return_cases if args.returns else cases
        for name, threads, ops in selected():
            measure(name, threads, ops, args.repeat, raw, args.arch)
    print(f'Read checks passed ({args.repeat} launches per case)', flush=True)
    if args.writes:
        reset_context()
        for op in ('R2B', 'R2B.WARP', '@!PT R2B'):
            subprocess.run([sys.executable, __file__, '--arch', args.arch, '--child', op], check=True, timeout=30)


if __name__ == '__main__':
    main()
