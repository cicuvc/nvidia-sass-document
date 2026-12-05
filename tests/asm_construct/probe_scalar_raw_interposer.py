"""Test GB202 same-domain RAW with independent instructions between the endpoints."""
import argparse
import gzip
import json
import tempfile
from itertools import product
from pathlib import Path

from probe_alu_to_imad_raw import PROLOGUE, SETTLE, STORE
from probe_fixed_raw_mio_return import native_template
from probe_scalar_raw_chain_recheck import MIXED, warp_samples
from assembler.runner import reset_context


OPS = ('IADD', 'FFMA', 'IMAD')
SEED = 0x3f803c00
PAIRS = 16
LOOPS = 16


# Even, disjoint destinations per four-instruction group. R34 and R70/R72
# are used by the timer/output epilogue only after the loop has drained SB3.
SCRATCH = (44, 46, 0, 2, 4, 8, 10, 12, 14, 16, 18, 20, 22, 24, 28, 30,
           34, 36, 38, 48, 52, 54, 56, 58, 68, 70, 72, 74, 76, 78, 82, 84)


def program(p, c, fillers, stalls, pad, independent, end_short, rotate=False):
    # Every op increments the same bit pattern by one. Filler reads/writes
    # disjoint registers, with the same source/destination parity as the chain.
    init = {25: 0x34000000, 26: 0x3f800000, 40: 100, 42: SEED, 50: SEED,
            62: SEED, 64: 1, 65: 0x34000000, 66: 0x3f800000, 80: LOOPS}
    lines = PROLOGUE + [f'MOV32I R{r}, {v:#x};{SETTLE}' for r, v in init.items()]
    lines += ['NOP;[7:7:{}:1:1]'] * pad
    lines += ['CS2R {R32,R33}, SR_CLOCKLO;[7:7:{}:5:0]', '#def_label(loop)']

    def bracket(stall):
        return f'[7:7:{{}}:{stall}:{int(end_short or stall >= 3)}]'

    producer = MIXED[p].format(dst='R40', src='R50')
    consumer = MIXED[c].format(dst='R50', src='R42' if independent else 'R40')
    for group in range(PAIRS):
        lines.append(f'{producer};{bracket(stalls[0])}')
        for index, (op, stall) in enumerate(zip(fillers, stalls[1:], strict=True)):
            dst = f'R{SCRATCH[2*group + index] if rotate else SCRATCH[index]}'
            control = bracket(stall)
            if op == 'NOP':
                filler = 'NOP'
            elif op == 'BREV':
                filler = f'BREV {dst}, R62'
                control = control.replace('[7:', '[3:', 1)
            else:
                filler = MIXED[op].format(dst=dst, src='R62')
                filler = filler.replace('R60', 'R64').replace('R26', 'R66').replace('R25', 'R65')
            lines.append(f'{filler};{control}')
        lines.append(f'{consumer};{SETTLE}')
    counter = SETTLE.replace('{}', '{3}') if 'BREV' in fillers else SETTLE
    lines += [f'IADD32I R80, PT, R80, -0x1;{counter}',
              'ISETP.NE.AND P0, PT, R80, RZ, PT;[7:7:{}:13:1]',
              '@P0 BRA #label(loop);[7:7:{}:5:1]',
              'CS2R {R34,R35}, SR_CLOCKLO;[7:7:{}:8:1]',
              f'{STORE}], R50;{SETTLE}', f'{STORE}+4], R32;{SETTLE}',
              f'{STORE}+8], R34;{SETTLE}']
    return lines


def layouts(two_fillers):
    if two_fillers:
        # Exhaust all positive stall partitions through gap 5. Include two
        # longer reference distances at the balanced split.
        for fillers in product(('NOP', *OPS), repeat=2):
            for gap in (3, 4, 5, 6, 8):
                for a in range(1, gap - 1):
                    for b in range(1, gap - a):
                        stalls = (a, b, gap - a - b)
                        if gap <= 5 or stalls in ((2, 2, 2), (2, 3, 3)):
                            yield fillers, stalls
    else:
        for middle, gap in product(('adj', 'NOP', *OPS), (3, 4, 5, 6, 8)):
            if middle == 'adj':
                yield (), (gap,)
            else:
                for first in sorted({1, gap // 2, gap-1}):
                    yield (middle,), (first, gap-first)


def replacement_layouts(two_fillers):
    # The same paired controls for all three replacements, including substituting
    # both NOPs. Change only which operation occupies the middle positions.
    for substitute in ('NOP', 'IADD3', 'BREV'):
        if not two_fillers:
            for gap in (3, 4, 5, 6, 8):
                for first in sorted({1, gap//2, gap-1}):
                    yield (substitute,), (first, gap-first)
            continue
        pairs = [(substitute, substitute)]
        for other in OPS:
            pairs.extend(((substitute, other), (other, substitute)))
        for fillers in pairs:
            for stalls in ((1, 1, 1), (1, 1, 2), (1, 2, 1), (2, 1, 1),
                           (1, 2, 2), (2, 2, 2), (2, 3, 3)):
                yield fillers, stalls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ptxas', default='/usr/local/cuda-13.4/bin/ptxas')
    parser.add_argument('--reps', type=int, default=4)
    parser.add_argument('--two-fillers', action='store_true', help='scan ordered pairs of independent instructions')
    parser.add_argument('--replace-nops', action='store_true',
                        help='compare NOP with IADD3 and MIO BREV in the selected layout')
    parser.add_argument('--only-fillers', help='repeat one ordered layout, e.g. BREV,BREV')
    args = parser.parse_args()
    if args.reps < 1:
        parser.error('reps must be positive')
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), args.ptxas)
    rows = []
    for p, c in product(OPS, repeat=2):
        reset_context()
        if args.replace_nops:
            scan = replacement_layouts(args.two_fillers)
        else:
            scan = layouts(args.two_fillers)
        if args.only_fillers:
            selected = tuple(args.only_fillers.split(','))
            scan = [(f, s) for f, s in scan if f == selected]
            if not scan:
                parser.error(f'no matching layout for {args.only_fillers}')
        for fillers, stalls in scan:
            for pad, independent, end_short in product((0, 1), (False, True), (False, True)):
                if not fillers and end_short:
                    continue
                lines = program(p, c, fillers, stalls, pad, independent, end_short, rotate=args.replace_nops)
                expected = SEED + (1 if independent else 2 * PAIRS * LOOPS)
                hist = warp_samples(template, lines, args.reps, expected)
                if independent and any(mask for _, _, mask, _ in hist):
                    raise AssertionError((p, c, fillers, stalls, pad, hist))
                if args.two_fillers or args.replace_nops:
                    layout = [fillers, stalls]
                else:
                    layout = [fillers[0] if fillers else 'adj', sum(stalls), stalls[0]]
                rows.append([p, c, *layout, pad, independent, end_short, hist])
        print(p, c, len(rows), flush=True)
    data = dict(gpu='RTX 5090', lanes=32, reps=args.reps, pairs=PAIRS, loops=LOOPS, seed=SEED,
                columns='producer consumer filler gap producer_stall pad independent end_short hist'.split(),
                histogram='lane0_word loop_clocks failed_lane_mask launches'.split(), rows=rows)
    if args.two_fillers or args.replace_nops:
        data['columns'] = 'producer consumer fillers stalls pad independent end_short hist'.split()
    args.output.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))


if __name__ == '__main__':
    main()
