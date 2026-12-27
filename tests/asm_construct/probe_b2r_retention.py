"""Check per-warp result retention across CTA barrier reuse on sm120.
Run under timeout. Phase flags live outside the snapshot area.
"""
import csv
import struct
import sys

from probe_b2r import CudaModule, kernel, state

FLAG_BASE = 0x4000


def publish(stage):
    # R4:R5 = output + 4*tid. Only lane zero writes its warp's flag.
    return [f'@P5 STG.E.STRONG.GPU [{{R4,R5}}+{FLAG_BASE + 512*stage}], R9;[7:1:{{}}:8:1]',
            'NOP;[7:7:{1}:8:1]']


def wait(stage, warps):
    ops = []
    for warp in warps:
        label = f'wait_{stage}_{warp}'
        addr = FLAG_BASE + 512 * stage + 128 * warp
        ops += [f'#def_label({label})',
                f'LDG.E.STRONG.GPU R7, [{{R2,R3}}+{addr}];[0:7:{{}}:8:1]',
                'SHFL.IDX PT, R8, R7, RZ, 0x1f;[1:7:{0}:8:1]',
                'ISETP.NE.AND P6, PT, R8, 1, PT;[7:7:{1}:13:1]',
                f'@P6 BRA #label({label})']
    return ops


def gate(stage):
    return publish(stage) + wait(stage, range(4))


def snapshot(label, a, b, values):
    return [(label + '_warp', 'B2R.WARP R6', values),
            (label + '_result', 'B2R.RESULT R6', values),
            (label + '_a', f'B2R R6, {a}', [0]*4),
            (label + '_b', f'B2R R6, {b}', [0]*4)]


def source(a, b, x, y, z, variant):
    # W0/W1 produce x on a and W2/W3 produce y on b.
    ops = ['MOV32I R9, 1', 'LOP3.LUT R7, R0, 31, RZ, 0xc0, !PT',
           'ISETP.EQ.AND P5, PT, R7, RZ, PT',
           'ISETP.LT.AND P0, PT, R0, 64, PT',
           f'ISETP.LT.AND P1, PT, R0, {x}, PT',
           f'ISETP.LT.AND P2, PT, R0, {64+y}, PT',
           f'@P0 BAR.RED.POPC {a}, 64, P1',
           f'@!P0 BAR.RED.POPC {b}, 64, P2', *gate(0)]
    if variant != 'unread':
        ops += snapshot('first', a, b, [x, x, y, y]) + gate(1)
    ops += [f'ISETP.LT.AND P3, PT, R0, {z}, PT']
    if variant == 'mixed':
        # W0 and W2 reuse b together. Then only W0 updates b once more.
        # The four warps finish with four distinct values across two IDs.
        ops += ['LOP3.LUT R7, R1, 1, RZ, 0xc0, !PT',
                'ISETP.EQ.AND P4, PT, R7, RZ, PT',
                f'ISETP.LT.AND P3, PT, R0, {z if z <= 32 else z+32}, PT',
                f'@P4 BAR.RED.POPC {b}, 64, P3', *gate(2)]
        ops += snapshot('mixed', a, b, [z, x, z, y]) + gate(3)
        ops += ['ISETP.EQ.AND P4, PT, R1, RZ, PT',
                'ISETP.LT.AND P3, PT, R0, 11, PT',
                f'@P4 BAR.RED.POPC {b}, 32, P3', *gate(4)]
        return ops + snapshot('final', a, b, [11, x, z, y])
    if variant == 'active':
        # W0 blocks inside RED. W1 waits for both observers to see the
        # live word and capture their own results before completing RED.
        ops += ['ISETP.EQ.AND P4, PT, R1, RZ, PT',
                'MOV R10, RZ', 'MOV R11, RZ', 'MOV R12, RZ',
                f'@P4 BAR.RED.POPC {b}, 64, P3',
                '@P4 BRA #label(finish)', '@P0 BRA #label(second)',
                '#def_label(observe)', f'B2R R10, {b};[0:7:{{}}:8:1]',
                'ISETP.EQ.AND P6, PT, R10, RZ, PT;[7:7:{0}:13:1]',
                '@P6 BRA #label(observe)',
                'B2R.WARP R11;[0:7:{}:8:1]', 'B2R.RESULT R12;[1:7:{}:8:1]',
                'NOP;[7:7:{0,1}:8:1]', *publish(2),
                'BRA #label(finish)', '#def_label(second)', *wait(2, (2, 3)),
                f'BAR.RED.POPC {b}, 64, P3', '#def_label(finish)']
    else:
        ops += [f'@P0 BAR.RED.POPC {b}, 64, P3']
    ops += gate(3)
    if variant == 'active':
        mid = state(1, 64, min(z, 32), 1)
        ops += [('live_b', 'MOV R6, R10', [0, 0, mid, mid]),
                ('live_warp', 'MOV R6, R11', [0, 0, y, y]),
                ('live_result', 'MOV R6, R12', [0, 0, y, y])]
    ops += snapshot('final', a, b, [z, z, y, y])
    return ops


def run(case, repeat):
    ops = source(*case)
    reads = [op for op in ops if isinstance(op, tuple)]
    mod = CudaModule(kernel(ops, 128))
    size = FLAG_BASE + 5 * 512
    buf = mod.devmem_alloc(size)
    for trial in range(repeat):
        mod.device_write(buf, b'\xcd'*FLAG_BASE + bytes(5 * 512))
        mod.launch('probe', grid=(1,), block=(128,), args=[buf])
        mod.synchronize()
        data = mod.device_read(buf, len(reads)*512)
        for j, (name, _, expected) in enumerate(reads):
            words = struct.unpack_from('<128I', data, j*512)
            for tid, word in enumerate(words):
                if word != expected[tid//32]:
                    raise AssertionError((case, trial, name, tid, hex(word), expected))
            yield [*case, trial, name, *words[::32]]
    mod.devmem_free(buf)


if __name__ == '__main__':
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow('id_a id_b x y z variant trial read w0 w1 w2 w3'.split())
    for inputs in ((3, 4, 17, 43, 29), (4, 3, 17, 43, 29), (3, 4, 43, 17, 53)):
        for variant in ('basic', 'active', 'unread', 'mixed'):
            writer.writerows(run((*inputs, variant), 20))
