"""Test explicit YIELD across a split sm120 CTA barrier. Run with a timeout:
timeout 60 python3 tests/asm_construct/probe_b2r_yield.py > yield.csv
"""
import csv
import sys

from probe_b2r_split_timing import launches, timed_ops

DEFER = 'SYNC.DEFER_BLOCKING'


def source(mode, stall, variant, gap, delay):
    # Same static BAR and YIELD PCs for lanes 5..31 then 0..4 of W0.
    pre = 'CS2R {R10,R11}, SR_CLOCKLO'
    switch = 'NOP' if variant == 'nop' else 'YIELD'
    switch_ops = ['NOP;[7:7:{}:1:1]'] * gap + [switch + ';[7:7:{}:5:1]']
    body = [] if variant == 'bare' else [pre]
    body.append(f'BAR.{mode} 3, 64;[7:7:{{}}:{stall}:1]')
    if variant != 'late':
        body.extend(switch_ops)
    mask = ['BMOV.32 R22, MACTIVE;[0:7:{}:5:1]', 'NOP;[7:7:{0}:5:1]']
    body.append('CS2R {R12,R13}, SR_CLOCKLO')
    if variant == 'mask_first':
        body.extend(mask)
    body += ['B2R.RESULT R14;[0:7:{}:8:1]', 'NOP;[7:7:{0}:8:1]',
             'CS2R {R20,R21}, SR_CLOCKLO']
    if variant == 'late':
        body.extend(switch_ops)
    if variant != 'mask_first':
        body.extend(mask)
    ops = timed_ops(mode, delay, body=body)
    if variant == 'bare':
        # Move the reference clock ahead of divergence so the sibling
        # can branch directly to BAR without a clock instruction first.
        ops.insert(ops.index('BSSY B0, #label(join)'), pre)
    ops.append(('active', 'MOV R6, R22', None))
    return ops


def experiment(mode, stall, variant, gap, delay, repeat=20):
    ops = source(mode, stall, variant, gap, delay)
    for trial, rows in launches(ops, repeat):
        base = rows['pre'][5]

        def value(key, lo, hi):
            values = set(rows[key][lo:hi])
            if len(values) != 1:
                raise AssertionError((key, lo, hi, values))
            return values.pop()

        def clock(key, lo, hi):
            return (value(key, lo, hi) - base) & 0xffffffff

        helpers = [clock(f'helper{i}', 32, 64) for i in range(2)]
        snapshots = [value(f'snap{i}', 32, 64) for i in range(2)]
        for lo, hi in ((5, 32), (0, 5)):
            times = [clock(key, lo, hi) for key in ('pre', 'post', 'read')]
            if variant == 'bare':
                times[0] = ''
            yield [mode, stall, variant, gap, delay, trial, lo, *times,
                   value('result', lo, hi), f"{value('active', lo, hi):08x}",
                   *helpers, *(f'{s:08x}' for s in snapshots)]


def cases():
    for mode in (DEFER, 'SYNC', 'ARV'):
        for stall in ((1, 2, 3, 4, 5, 6, 13) if mode == DEFER else (1, 6, 13)):
            for variant in ('nop', 'yield'):
                yield mode, stall, variant, 0, 128
    for stall in (1, 5, 6, 13):
        for variant in ('bare', 'late', 'mask_first'):
            yield DEFER, stall, variant, 0, 128
        for delay in (64, 512):
            yield DEFER, stall, 'yield', 0, delay
    for gap in (1, 2, 4):
        yield DEFER, 1, 'yield', gap, 128


if __name__ == '__main__':
    out = csv.writer(sys.stdout, lineterminator='\n')
    out.writerow(('mode stall variant gap delay trial first_lane pre_bar post_slot '
                  'after_result result active helper0 helper1 snapshot0 snapshot1').split())
    for case in cases():
        out.writerows(experiment(*case))
