"""Pair sm120 uniform loop backedges while only increasing issue delays."""

from argparse import ArgumentParser
import ctypes as C
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_kernel, import_sass
from assembler.sass_schedule import _bracket
from experiments.sm120_schedule.benchmark import (
    CONTROL_MASK, THREADS, TUNED, VARIANTS, checked_launches, load_images,
)


# Each chain gets one update per unrolled group. The loop branch is shared.
SIZES = ((1, 16), (2, 8), (4, 4), (8, 2), (4, 8), (8, 4), (16, 2),
         (8, 8), (12, 1), (16, 1), (24, 1), (3, 8))
SHORT = tuple((n, 1) for n in range(2, 12)) + ((5, 2), (6, 2), (7, 2), (9, 2), (10, 2), (11, 2))
# 'native' is the unmodified direct SASS reference used by checked_launches.
# Unlike the CUDA comparison, all words here come from this repository.
CHANGES = {
    'native': (0, None), 'open': (0, 0), 'close': (0, 1),
    'w3': (3, 1), 'w4': (4, 1), 'w5': (5, 1), 'w6': (6, 1),
    'w6open': (6, 0), 'w7': (7, 1), 'w9': (9, 1),
}


def kernel(kind, chains, groups, padding=0):
    # Every launch has at least one round. The integer recurrence depends on
    # the global thread ID and the FFMA recurrence uses finite positive data.
    lines = [
        '#fn probe(out<8>, rounds<4>) {', 'S2R R0,SR_TID.X;', 'S2R R1,SR_CTAID.X;',
        'LDC.64 {R2,R3},#param(out);', 'LDCU UR4,#param(rounds);',
        'IMAD R5,R1,0x80,R0;', 'IMAD.WIDE.U32 {R2,R3},R5,4,{R2,R3};',
        'MOV32I R10,0x3f7ff972;' if kind == 'FFMA' else 'MOV32I R10,0x19660d;',
        'MOV32I R11,0x3f800000;' if kind == 'FFMA' else 'MOV R11,R5;',
    ]
    for j in range(chains):
        x = struct.unpack('<I', struct.pack('<f', j+1))[0] if kind == 'FFMA' else j+1
        lines.append(f'MOV32I R{16+j},{x:#x};')
    lines += ['NOP;'] * padding
    lines += ['#def_label(loop)', 'UIADD3 UR4,UPT,UPT,UR4,-0x1,URZ;',
              'UISETP.NE.U32.AND UP0,UPT,UR4,URZ,UPT;']
    for _ in range(groups):
        for j in range(chains):
            lines.append(f'{kind} R{16+j},R{16+j},R10,R11;')
    lines.append('BRA.U UP0,#label(loop);')
    for j in range(1, chains):
        lines.append(f'IADD R16,PT,R16,R{16+j};')
    return '\n'.join([*lines, 'STG.E [{R2,R3}],R16;', 'EXIT;', '}'])


def oracle(kind, chains, groups, grid, rounds):
    """Return one modular sum of the final accumulator words per thread."""
    if kind == 'FFMA':
        fma = C.CDLL('libm.so.6').fmaf
        fma.argtypes, fma.restype = [C.c_float] * 3, C.c_float
        total = 0
        for j in range(chains):
            v = j + 1
            for _ in range(groups * rounds):
                v = fma(v, 0.9999, 1)
            total += struct.unpack('<I', struct.pack('<f', v))[0]
        return struct.pack('<I', total & 0xffffffff) * THREADS * grid
    data = bytearray()
    for i in range(THREADS * grid):
        total = chains * (chains + 1) // 2
        for _ in range(groups * rounds):
            total = (total * 0x19660d + chains * i) & 0xffffffff
        data.extend(struct.pack('<I', total))
    return bytes(data)


def build(kind, chains, groups, padding=0, changes=CHANGES):
    text = kernel(kind, chains, groups, padding)
    schedule = import_sass(text).schedule(**VARIANTS['tuned'])
    branch, = [i for i in schedule.instructions if i.mnemonic == 'BRA']
    pc = branch.id
    head = pc - 2 - chains * groups
    if schedule.instructions[head].mnemonic != 'UIADD3' or branch.controls['batch_t']:
        raise ValueError(f'i{pc}: unexpected loop body or branch reuse')
    controls = [i.complete_controls() for i in schedule.instructions]
    base = controls[pc].stall
    stats = dict(base_stall=base, end_group=controls[pc].yield_val,
                 loop_stalls=sum(c.stall for c in controls[head:pc+1]), sha256={})
    images = {}
    reference = schedule.encode()
    for name, (minimum, end) in changes.items():
        controls[pc].stall = max(base, minimum)
        if end is not None:
            controls[pc].yield_val = 1 if controls[pc].stall > 11 else end
        schedule._with_controls(controls).verify_schedule(latency_profile=TUNED)
        stream = iter(_bracket(c) for c in controls)
        explicit = re.sub(';', lambda _: ';' + next(stream), text)
        result = assemble_kernel(explicit, strict_deps=True)
        for i, ((lo, hi), (l0, h0)) in enumerate(zip(result.encoded, reference, strict=True)):
            mask = CONTROL_MASK if pc == i else 0
            if lo != l0 or (hi ^ h0) & ~mask:
                raise ValueError(f'i{i}: changed the fixed probe')
        images[name] = result.code
        stats['sha256'][name] = sha256(result.code).hexdigest()
    return stats, images


def run_case(kind, chains, groups, padding, changes, args, rng, report):
    stats, images = build(kind, chains, groups, padding, changes)
    name = f'{kind}_{chains}x{groups}'
    if args.suite == 'alignment':
        name += f'_pad{padding}'
    print(name, stats['base_stall'], stats['end_group'], stats['loop_stalls'], flush=True)
    if args.static_only:
        return name, stats
    if 'device' not in report:
        modules = load_images(images, report)
    else:
        modules = {k: CudaModule(v) for k, v in images.items()}
    for rounds in (1, 3, 9):
        expected = oracle(kind, chains, groups, 4, rounds)
        checked_launches(modules, 'probe', 4, [], lambda out: [out, rounds], expected, timing=None)
    if args.verify_only:
        return name, stats
    stats['timings'] = {}
    for grid, rounds in ((64, 512), (1024, 256)):
        timing = dict(pairs=args.pairs, batch=args.batch, seed=rng.getrandbits(32))
        values = checked_launches(modules, 'probe', grid, [], lambda out: [out, rounds], None,
                                  timing=timing)
        print(name, grid, *(f'{k}={v["ratio"]:.3f}' for k, v in values.items()), flush=True)
        stats['timings'][grid] = dict(rounds=rounds, versions=values)
    return name, stats


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('chains', 'short', 'alignment'), default='chains')
    parser.add_argument('--seed', type=int, default=317)
    parser.add_argument('--batch', type=int, default=8)
    parser.add_argument('--pairs', type=int, default=11)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--static-only', action='store_true')
    mode.add_argument('--verify-only', action='store_true')
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    sizes = {'chains': SIZES, 'short': SHORT, 'alignment': ((8, 4),)}[args.suite]
    padding = range(8) if args.suite == 'alignment' else (0,)
    changes = CHANGES
    if args.suite != 'chains':
        changes = {k: CHANGES[k] for k in ('native', 'close', 'w4', 'w5', 'w6', 'w6open')}
    report = dict(seed=args.seed, pairs=args.pairs, batch=args.batch, suite='backedge',
                  matrix=args.suite, reference='tuned',
                  latency_sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in TUNED},
                  cases={})
    for kind in ('FFMA', 'IMAD'):
        for chains, groups in sizes:
            for pad in padding:
                name, case = run_case(kind, chains, groups, pad, changes, args, rng, report)
                report['cases'][name] = case
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
