#!/usr/bin/env python3
"""Measure WnEG vs Wn by differencing two unroll lengths on one GB202 warp."""
import argparse
import gzip
import json
import tempfile
from itertools import product
from pathlib import Path

from probe_alu_to_imad_raw import PROLOGUE, SETTLE, STORE
from probe_scalar_raw_crossings import program
from probe_scalar_raw_chain_recheck import warp_samples
from probe_fixed_raw_mio_return import native_template
from assembler.runner import reset_context


def paired_windows(template, op):
    # Three timestamps in one loop iteration. Warm both instruction streams,
    # then export their last intervals. Reverse the order in a second binary.
    rows = []
    following_forms = ('same', 'W1', 'W5') if op == 'NOP' else ('same',)
    body = {'NOP': 'NOP', 'IADD3': 'IADD3 R50, R50, R60, RZ',
            'FADD': 'FADD R50, R50, R25'}[op]
    for n, following in product(range(1, 7), following_forms):
        for length, first_eg in product((32, 64), (0, 1)):
            lines = PROLOGUE + [f'MOV32I R80, 16;{SETTLE}',
                                f'MOV32I R50, 0x3f803c00;{SETTLE}',
                                f'MOV32I R25, 0x34000000;{SETTLE}', '#def_label(loop)']
            for tick, eg in ((32, first_eg), (34, 1 - first_eg)):
                lines.append(f'CS2R {{R{tick},R{tick+1}}}, SR_CLOCKLO;[7:7:{{}}:5:0]')
                for i in range(length):
                    stall, flag = n, eg
                    if following != 'same' and i % 2:
                        stall, flag = int(following[1:]), 0
                    lines.append(f'{body};[7:7:{{}}:{stall}:{flag}]')
            lines += ['CS2R {R36,R37}, SR_CLOCKLO;[7:7:{}:5:0]',
                      f'IADD32I R80, PT, R80, -0x1;{SETTLE}',
                      'ISETP.NE.AND P0, PT, R80, RZ, PT;[7:7:{}:13:1]',
                      '@P0 BRA #label(loop);[7:7:{}:5:1]',
                      f'IADD R50, PT, R34, -R32;{SETTLE}',
                      f'{STORE}], R50;{SETTLE}', f'{STORE}+4], R34;{SETTLE}',
                      f'{STORE}+8], R36;{SETTLE}']
            hist = warp_samples(template, lines, 24)
            rows.append(dict(op=op, stall=n, following=following, length=length,
                             first_eg=first_eg, hist=hist))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--ptxas', default='/usr/local/cuda-13.4/bin/ptxas')
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), args.ptxas)
    rows = []
    # NOP isolates dispatch. The two RAW chains check actual results as well.
    for op in ('NOP', 'IADD3', 'FADD'):
        reset_context()
        for stall, eg, length in product(range(1, 7), (0, 1), (32, 64)):
            lines, expected = program([op if op != 'NOP' else 'IADD3'] * length,
                                      'all4', False, 0)
            begin = lines.index('#def_label(loop)') + 1
            for i in range(begin, begin + length):
                body = 'NOP' if op == 'NOP' else lines[i].split(';')[0]
                lines[i] = f'{body};[7:7:{{}}:{stall}:{eg}]'
            if op == 'NOP':
                expected = 0x3f803c00
            hist = warp_samples(template, lines, 12)
            if (op == 'NOP' or stall >= 5) and any(v != expected for v, _, _ in hist):
                raise ValueError((op, stall, eg, length, hist))
            rows.append(dict(op=op, stall=stall, yield_bit=eg, length=length,
                             expected=expected, hist=hist))
    data = dict(loops=16, reps=12, lanes=32, gpu='RTX 5090',
                hist_columns=['value', 'loop_clocks', 'launches'], cases=rows)
    data['paired'] = [case for op in ('NOP', 'IADD3', 'FADD')
                      for case in paired_windows(template, op)]
    data['paired_hist_columns'] = ['first_clocks', 'second_clocks', 'launches']
    args.output.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))


if __name__ == '__main__':
    main()
