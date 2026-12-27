"""Localize the sm120 deferred barrier wait on a sibling execution group.
Run under timeout. The first clock after X has no dependency on X.
The next follows the result capture and any required scoreboard wait.
"""
import csv
import sys

from probe_b2r_split_timing import launches

# name, X, write SB, read SB. R8 is a defined sentinel when X has no GPR dest.
TESTS = [
    ('MOV', 'MOV R8, R9', 7, 7),
    ('IADD3', 'IADD3 R8, R9, 1, RZ', 7, 7),
    ('FFMA', 'FFMA R8, R9, R9, R9', 7, 7),
    ('UIADD3', 'UIADD3 UR12, UR8, URZ, URZ', 7, 7),
    ('UMOV', 'UMOV UR12, UR8', 7, 7),
    ('NOP', 'NOP', 7, 7),
    ('NOP.off', '@!PT NOP', 7, 7),
    ('CS2R', 'CS2R {R8,R9}, SR_CLOCKLO', 7, 7),
    ('S2R', 'S2R R8, SR_TID.X', 0, 7),
    ('S2R.clock', 'S2R R8, SR_CLOCKLO', 0, 7),
    ('BMOV', 'BMOV.32 R8, MACTIVE', 0, 7),
    ('B2R.live', 'B2R R8, 3', 0, 7),
    ('B2R.other', 'B2R R8, 4', 0, 7),
    ('B2R.WARP', 'B2R.WARP R8', 0, 7),
    ('B2R.RESULT', 'B2R.RESULT R8', 0, 7),
    ('MUFU', 'MUFU.RCP R8, R9', 0, 7),
    ('SHFL', 'SHFL.IDX PT, R8, R9, RZ, 0x1f', 0, 7),
    ('LDC', 'LDC R8, #param(out)', 0, 7),
    ('LDS', 'LDS R8, [RZ]', 0, 7),
    ('LDG', 'LDG.E R8, [{R4,R5}]', 0, 7),
    ('BAR.ARV', 'BAR.ARV 4, 64', 7, 7),
    ('BAR.off', '@!PT BAR.ARV 4, 64', 7, 7),
    ('BAR.false', '@P2 BAR.ARV 4, 64', 7, 7),
    ('BAR.reg', 'BAR.ARV R7, 64', 7, 7),
    ('BAR.reg.rd', 'BAR.ARV R7, 64', 7, 0),
]


def source(test, pending, delay, stall):
    name, x, wr, rd = test
    mode = 'SYNC.DEFER_BLOCKING' if pending else 'ARV'
    req = '0' if 0 in (wr, rd) else ''
    capture = 'UR12' if name in ('UIADD3', 'UMOV') else 'R8'
    ops = ['#pragma SHARED(1024)', 'MOV32I R7, 4', 'MOV32I R8, 0xabcd',
           'MOV32I R9, 0x3f800000', 'UMOV UR8, 42',
           'ISETP.EQ.AND P1, PT, R0, 0, PT', '@P1 STS [RZ], R9;[7:1:{}:8:1]',
           'ISETP.LT.AND P0, PT, R0, 5, PT', 'ISETP.GE.AND P2, PT, R0, 32, PT',
           'BAR.SYNC 2;[7:7:{1}:13:1]', 'BSSY B0, #label(join)', '@P2 BRA #label(sync)',
           '@P0 BRA #label(sibling)', 'CS2R {R10,R11}, SR_CLOCKLO',
           f'BAR.{mode} 3, 64;[7:7:{{}}:1:1]', 'YIELD;[7:7:{}:5:1]', 'BRA #label(sync)',
           '#def_label(sibling)', 'CS2R {R12,R13}, SR_CLOCKLO',
           f'{x};[{wr}:{rd}:{{}}:{stall}:1]', 'CS2R {R14,R15}, SR_CLOCKLO',
           f'MOV R20, {capture};[7:7:{{{req}}}:8:1]', 'CS2R {R16,R17}, SR_CLOCKLO']
    # G1 contributes once to ID 4. If X does not do this, issue a separate
    # ARV after all three markers, before the convergence point.
    if name not in ('BAR.ARV', 'BAR.reg', 'BAR.reg.rd'):
        ops += ['BAR.ARV 4, 64']
    ops += ['#def_label(sync)', 'BSYNC B0', '#def_label(join)']
    for i, bar in enumerate((3, 4)):
        ops += ['NOP'] * delay
        ops += [(f'b3_{i}', 'B2R R6, 3', None), (f'b4_{i}', 'B2R R6, 4', None),
                f'CS2R {{R{22+2*i},R{23+2*i}}}, SR_CLOCKLO', f'@P2 BAR.ARV {bar}, 64']
    ops += ['BAR.SYNC 2', ('end3', 'B2R R6, 3', None), ('end4', 'B2R R6, 4', None)]
    for key, reg in [('base', 10), ('pre', 12), ('post', 14), ('used', 16),
                     ('value', 20), ('h0', 22), ('h1', 24)]:
        ops.append((key, f'MOV R6, R{reg}', None))
    return ops


def samples(test, pending, delay, repeat, stall=8):
    for trial, rows in launches(source(test, pending, delay, stall), repeat):
        def uniform(key, lo, hi):
            values = set(rows[key][lo:hi])
            if len(values) != 1:
                raise AssertionError((test, trial, key, values))
            return values.pop()

        base = uniform('base', 5, 32)
        pre, post, used = [(uniform(key, 0, 5) - base) & 0xffffffff
                           for key in ('pre', 'post', 'used')]
        helpers = [(uniform(key, 32, 64) - base) & 0xffffffff for key in ('h0', 'h1')]
        snaps = [uniform(key, 32, 64) for key in ('b3_0', 'b4_0', 'b3_1', 'b4_1')]
        assert uniform('end3', 0, 64) == uniform('end4', 0, 64) == 0
        value = rows['value'][0]
        clock = (value - base) & 0xffffffff if test[0] in ('S2R.clock', 'CS2R') else ''
        yield [test[0], int(pending), delay, stall, trial, pre, post, used, *helpers,
               *(f'{v:08x}' for v in snaps), f"{value:08x}", clock]


if __name__ == '__main__':
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('op pending delay stall trial pre post used helper0 helper1 '
                     'b3_0 b4_0 b3_1 b4_1 lane0 x_clock').split())
    for test in TESTS:
        for pending in (False, True):
            for delay in (128, 512):
                writer.writerows(samples(test, pending, delay, 20))
            if test[0] in ('BAR.ARV', 'BAR.off', 'NOP', 'S2R.clock', 'MOV', 'B2R.live'):
                for stall in (1, 5, 13):
                    writer.writerows(samples(test, pending, 128, 20, stall))
