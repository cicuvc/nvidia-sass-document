"""RTX 5090 split warp, two barrier IDs. Run under a process timeout:
timeout 60 python3 tests/asm_construct/probe_b2r_two_ids.py > two_ids.csv
"""
import csv
import sys

from probe_b2r_split_timing import launches

DEFER = 'SYNC.DEFER_BLOCKING'


def source(form, m0, m1, first, reverse, stall, delay, switch):
    second = 7 - first  # 3 and 4
    ops = ['ISETP.LT.AND P0, PT, R0, 5, PT', 'ISETP.GE.AND P2, PT, R0, 32, PT',
           f'MOV32I R8, {first}', f'@P0 MOV32I R8, {second}', 'BAR.SYNC 2',
           'BSSY B0, #label(join)', '@P2 BRA #label(sync)', '@P0 BRA #label(site)']

    def body(mode, bar, clocks):
        # For the bracketed case, six clock reads on G1 before BAR and
        # one directly after it. The extra markers are only used on G1.
        before = [f'CS2R {{R{r},R{r+1}}}, SR_CLOCKLO'
                  for r in [10, 24, 26, 28, 30, 32][:clocks]]
        after = ['CS2R {R34,R35}, SR_CLOCKLO'] if clocks == 6 else []
        return [*before, f'BAR.{mode} {bar}, 64;[7:7:{{}}:{stall}:1]', *after,
                f'{switch};[7:7:{{}}:5:1]', 'CS2R {R12,R13}, SR_CLOCKLO',
                'B2R.RESULT R14;[0:7:{}:8:1]', 'NOP;[7:7:{0}:8:1]',
                'CS2R {R20,R21}, SR_CLOCKLO', 'BMOV.32 R22, MACTIVE;[0:7:{}:5:1]',
                'NOP;[7:7:{0}:5:1]']

    if form == 'register':
        # Same static BAR and YIELD PCs. R8 is uniform within each group.
        assert m0 == m1
        ops += ['NOP', '#def_label(site)'] + body(m0, 'R8', 1)
    else:
        ops += body(m0, first, 1) + ['BRA #label(sync)', '#def_label(site)']
        ops += body(m1, second, {'immediate': 1, 'bare': 0, 'bracketed': 6}[form])
    ops += ['#def_label(sync)', 'BSYNC B0', '#def_label(join)']
    # W1 samples both IDs before each contribution. W0 reaches the
    # same code after BSYNC but predicates both helper arrivals off.
    order = (second, first) if reverse else (first, second)
    for i, bar in enumerate(order):
        ops += ['NOP'] * delay
        ops += [(f'b3_{i}', 'B2R R6, 3', None), (f'b4_{i}', 'B2R R6, 4', None),
                f'CS2R {{R{16+i*2},R{17+i*2}}}, SR_CLOCKLO', f'@P2 BAR.ARV {bar}, 64']
    ops += ['BAR.SYNC 2', ('end3', 'B2R R6, 3', None), ('end4', 'B2R R6, 4', None)]
    regs = [('pre', 10), ('post', 12), ('result', 14), ('read', 20),
            ('active', 22), ('h0', 16), ('h1', 18)]
    if form == 'bracketed':
        regs += [('last', 32), ('next', 34)]
    ops += [(name, f'MOV R6, R{reg}', None) for name, reg in regs]
    return ops


def cases():
    for form in ('register', 'immediate'):
        for first in (3, 4):
            for reverse in (False, True):
                yield form, DEFER, DEFER, first, reverse, 1, 128, 'YIELD'
        for mode in ('SYNC', 'ARV'):
            yield form, mode, mode, 3, False, 1, 128, 'YIELD'
        for stall, switch in ((1, 'NOP'), (5, 'YIELD'), (6, 'YIELD'), (13, 'YIELD')):
            yield form, DEFER, DEFER, 3, False, stall, 128, switch
    for m0, m1 in ((DEFER, DEFER), (DEFER, 'ARV'), ('ARV', DEFER), ('ARV', 'ARV')):
        for form in ('bare', 'immediate', 'bracketed'):
            for delay in (64, 128, 512):
                yield form, m0, m1, 3, False, 1, delay, 'YIELD'


def samples(case, repeat=20):
    form, m0, m1, first, reverse, stall, delay, switch = case
    for trial, rows in launches(source(*case), repeat):
        def uniform(key, lo, hi):
            values = set(rows[key][lo:hi])
            if len(values) != 1:
                raise AssertionError((case, trial, key, values))
            return values.pop()

        base = uniform('pre', 5, 32)

        def clock(key, lo, hi):
            return (uniform(key, lo, hi) - base) & 0xffffffff

        snaps = [uniform(f'b{b}_{i}', 32, 64) for i in range(2) for b in (3, 4)]
        h0, h1 = [clock(f'h{i}', 32, 64) for i in range(2)]
        pre = clock('pre', 0, 5) if form != 'bare' else ''
        last, nxt = ([clock(key, 0, 5) for key in ('last', 'next')]
                     if form == 'bracketed' else ('', ''))
        yield [*case, trial, pre, last, nxt, h0, h1, *(f'{s:08x}' for s in snaps),
               *[clock(key, lo, hi) for key in ('post', 'read') for lo, hi in ((5, 32), (0, 5))],
               uniform('result', 5, 32), uniform('result', 0, 5),
               f"{uniform('active', 5, 32):08x}", f"{uniform('active', 0, 5):08x}"]
        assert uniform('end3', 0, 64) == uniform('end4', 0, 64) == 0
        # Verify the observed model on this machine. Unknown timing or
        # different hardware behavior should fail visibly.
        a, b, c, d = snaps if first == 3 else [snaps[i] for i in (1, 0, 3, 2)]
        assert (a, b) == (0x80201b01, 0x80200501 if m0 == 'ARV' else 0)
        assert (c, d) == ((0x80201b01, 0x80202001) if reverse else (0, 0x80200501))
        if form == 'bracketed':
            assert pre < last < h0 and (nxt < h0) == (m0 == 'ARV')


if __name__ == '__main__':
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('form g0 g1 first_id reverse stall delay switch trial g1_pre g1_last g1_next '
                     'helper0 helper1 b3_0 b4_0 b3_1 b4_1 post0 post1 read0 read1 '
                     'result0 result1 active0 active1').split())
    for config in cases():
        writer.writerows(samples(config))
