"""Observe two generations of one CTA barrier from a third warp on sm120.
timeout 60 python3 tests/asm_construct/probe_b2r_turnover.py > turnover.csv
"""
import csv
import struct
import sys

from probe_b2r import CudaModule, kernel

N = 48


def source(delay, gap, spacing, serial, inspect):
    # W0 takes the same static SYNC twice. In the gap control both
    # paths add NOPs, which hold G1 before BAR until G0 is released.
    ops = ['ISETP.LT.AND P0, PT, R0, 5, PT', 'ISETP.EQ.AND P1, PT, R1, 1, PT',
           'ISETP.EQ.AND P2, PT, R1, 2, PT', 'BAR.SYNC 2',
           '@P2 BRA #label(observer)', '@P1 BRA #label(helper)',
           'BSSY B0, #label(join)', '@P0 BRA #label(site)', 'NOP', '#def_label(site)',
           'CS2R {R10,R11}, SR_CLOCKLO', *(['NOP'] * gap),
           'BAR.SYNC.DEFER_BLOCKING 3, 64;[7:7:{}:1:1]', 'YIELD;[7:7:{}:5:1]',
           'CS2R {R12,R13}, SR_CLOCKLO',
           'B2R.RESULT R14;[0:7:{}:8:1]', 'NOP;[7:7:{0}:8:1]',
           'CS2R {R16,R17}, SR_CLOCKLO', 'BSYNC B0', '#def_label(join)',
           'BRA #label(done)', '#def_label(helper)', *(['NOP'] * delay),
           'CS2R {R18,R19}, SR_CLOCKLO', 'BAR.ARV 3, 64;[7:7:{}:6:1]',
           'B2R R20, 3;[0:7:{}:6:1]', 'B2R.RESULT R21;[1:7:{}:6:1]',
           'NOP;[7:7:{0,1}:8:1]', *(['NOP'] * 256),
           'B2R R22, 3;[0:7:{}:6:1]', 'CS2R {R24,R25}, SR_CLOCKLO;[7:7:{0}:8:1]',
           'BAR.ARV 3, 64', 'B2R.RESULT R26;[0:7:{}:6:1]', 'NOP;[7:7:{0}:8:1]',
           'BRA #label(done)', '#def_label(observer)', *(['NOP'] * (100 if serial else 110))]
    regs = [('pre', 10), ('post', 12), ('result', 14), ('read', 16),
            ('h0', 18), ('immediate', 20), ('res0', 21), ('before1', 22), ('h1', 24), ('res1', 26)]
    if inspect:
        # This intentionally changes the sequence. The first B2R on G1
        # waits for G0, before G1 can contribute to the second generation.
        site = ops.index('BAR.SYNC.DEFER_BLOCKING 3, 64;[7:7:{}:1:1]')
        ops[site:site] = ['B2R.RESULT R28;[0:7:{}:6:1]', 'B2R.WARP R29;[1:7:{}:6:1]',
                          'B2R R30, 3;[2:7:{}:6:1]', 'NOP;[7:7:{0,1,2}:8:1]']
        regs += [('prev_result', 28), ('prev_warp', 29), ('prev_bar', 30)]
    # W2 never contributes to ID 3. Keep every sample in registers.
    # In serial mode the next clock bounds completion of the prior B2R.
    for i in range(N):
        r = 32 + i * 4
        ops += [f'CS2R {{R{r},R{r+1}}}, SR_CLOCKLO;[7:7:{{}}:{spacing}:1]',
                f'B2R R{r+2}, 3;[{i%6}:7:{{}}:{spacing}:1]']
        if serial:
            ops.append(f'NOP;[7:7:{{{i % 6}}}:2:1]')
        regs += [(f't{i}', r), (f'b{i}', r+2)]
    ops += ['NOP;[7:7:{0,1,2,3,4,5}:13:1]', '#def_label(done)', 'BAR.SYNC 2',
            ('end', 'B2R R6, 3', None)]
    return ops + [(key, f'MOV R6, R{r}', None) for key, r in regs]


def run(delay, gap, spacing, repeat, serial, inspect):
    ops = source(delay, gap, spacing, serial, inspect)
    names = [op[0] for op in ops if isinstance(op, tuple)]
    mod = CudaModule(kernel(ops, 96))
    size = 384 * len(names)
    buf = mod.devmem_alloc(size)
    for trial in range(repeat):
        mod.device_write(buf, b'\xcd' * size)
        mod.launch('probe', grid=(1,), block=(96,), args=[buf])
        mod.synchronize()
        data = mod.device_read(buf, size)
        rows = {key: struct.unpack_from('<96I', data, i * 384) for i, key in enumerate(names)}

        def get(key, a, b):
            v = set(rows[key][a:b])
            if len(v) != 1:
                raise ValueError((key, v))
            return v.pop()

        h = get('h0', 32, 64)

        def t(key, a, b):
            return (get(key, a, b) - h + 2**31) % 2**32 - 2**31

        assert get('end', 0, 96) == 0
        meta = [int(serial), delay, gap, spacing, trial, t('pre', 5, 32), t('pre', 0, 5),
                t('post', 5, 32), t('post', 0, 5), t('read', 5, 32), t('read', 0, 5),
                get('result', 5, 32), get('result', 0, 5), f"{get('immediate', 32, 64):08x}",
                get('res0', 32, 64), f"{get('before1', 32, 64):08x}", t('h1', 32, 64),
                get('res1', 32, 64)]
        if inspect:
            meta += [get('prev_result', 0, 5), get('prev_warp', 0, 5),
                     f"{get('prev_bar', 0, 5):08x}"]
        else:
            meta += ['', '', '']
        samples = [(t(f't{i}', 64, 96), get(f'b{i}', 64, 96)) for i in range(N)]
        yield meta, samples
    mod.devmem_free(buf)


if __name__ == '__main__':
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('serial helper_delay gap spacing trial pre0 pre1 post0 post1 '
                     'read0 read1 result0 result1 w1_after_first w1_result0 '
                     'w1_before_second h1 w1_result1 g1_result g1_warp g1_bar sample w2_clock w2_bar').split())
    for serial in (True, False):
        for gap, inspect in ((0, False), (8, False), (0, True)):
            for delay in (124, 128, 132):
                for meta, samples in run(delay, gap, 4, 20, serial, inspect):
                    for index, (clock, word) in enumerate(samples):
                        writer.writerow([*meta, index, clock, f'{word:08x}'])
