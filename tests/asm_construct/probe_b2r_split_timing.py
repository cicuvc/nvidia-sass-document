"""RTX 5090 split barrier timing. Run under timeout, e.g. timeout 30 python3
tests/asm_construct/probe_b2r_split_timing.py > split_timing.csv
"""
import csv
import struct
import sys

from probe_b2r import CudaModule, kernel, state


def timed_ops(mode, delay, k=5, *, body=None):
    # W0 falls through with lanes k..31, then executes the taken path
    # with lanes 0..k-1. Both paths use the exact same clock and BAR PCs.
    ops = [f'ISETP.LT.AND P0, PT, R0, {k}, PT',
           'ISETP.GE.AND P2, PT, R0, 32, PT', 'BAR.SYNC 2',
           'BSSY B0, #label(join)', '@P2 BRA #label(sync)',
           '@P0 BRA #label(site)', 'NOP', '#def_label(site)']
    if body is None:
        body = ['CS2R {R10,R11}, SR_CLOCKLO', f'BAR.{mode} 3, 64',
           'CS2R {R12,R13}, SR_CLOCKLO',
           'B2R.RESULT R14;[0:7:{}:8:1]\n NOP;[7:7:{0}:8:1]\n NOP',
           'CS2R {R20,R21}, SR_CLOCKLO']
    ops += body + ['#def_label(sync)', 'BSYNC B0', '#def_label(join)']
    # Only W1's samples and ARV timestamps are used. W0 reaches this
    # code after its BSYNC and predicates both ARVs off.
    for i in range(2):
        ops += ['NOP'] * delay
        ops += [(f'snap{i}', 'B2R R6, 3', None),
                f'CS2R {{R{16 + i*2},R{17 + i*2}}}, SR_CLOCKLO', '@P2 BAR.ARV 3, 64']
    ops += ['BAR.SYNC 2']
    for label, reg in [('pre', 10), ('post', 12), ('result', 14), ('read', 20),
                       ('helper0', 16), ('helper1', 18)]:
        ops.append((label, f'MOV R6, R{reg}', None))
    return ops


def launches(ops, repeat):
    labels = [op[0] for op in ops if isinstance(op, tuple)]
    mod = CudaModule(kernel(ops, 64))
    size = 256 * len(labels)
    buf = mod.devmem_alloc(size)
    for trial in range(repeat):
        mod.device_write(buf, b'\xcd' * size)
        mod.launch('probe', grid=(1,), block=(64,), args=[buf])
        mod.synchronize()
        data = mod.device_read(buf, size)
        rows = {key: struct.unpack_from('<64I', data, i * 256) for i, key in enumerate(labels)}

        yield trial, rows
    mod.devmem_free(buf)


def sample(mode, delay, repeat=20, k=5):
    for trial, rows in launches(timed_ops(mode, delay, k), repeat):
        def uniform(key, start, stop):
            values = set(rows[key][start:stop])
            if len(values) != 1:
                raise AssertionError((mode, delay, trial, key, values))
            return values.pop()

        base = rows['pre'][k]
        for i, (start, stop) in enumerate(((k, 32), (0, k))):
            pre, post, read = [(uniform(key, start, stop) - base) & 0xffffffff
                               for key in ('pre', 'post', 'read')]
            result = uniform('result', start, stop)
            snap = uniform(f'snap{i}', 32, 64)
            helper = (uniform(f'helper{i}', 32, 64) - base) & 0xffffffff
            yield [mode, delay, trial, start, stop - 1, pre, post, read,
                   result, f'{snap:08x}', helper]
            if mode != 'ARV':
                assert snap == state(0, 64, stop - start, 1)
                assert result == 32 + stop - start
                assert pre < helper < read
                assert (post > helper) == (mode == 'SYNC')
            else:
                assert read < ((rows['helper0'][32] - base) & 0xffffffff)
            if i:
                assert pre > first_read
            else:
                first_read = read


if __name__ == '__main__':
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow('mode delay_nops trial first_lane last_lane before_bar after_bar after_result result w1_snapshot before_w1_arv'.split())
    for mode in ('SYNC', 'SYNC.DEFER_BLOCKING', 'ARV'):
        for delay in (64, 128, 512):
            writer.writerows(sample(mode, delay))
