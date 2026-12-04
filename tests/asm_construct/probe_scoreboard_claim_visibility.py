"""GB202 write-scoreboard visibility probe from the FP32 cuBLAS PC 235 case.

Output is the number of wrong lane values. The no-wait and too-early-wait
variants intentionally read a register early. All memory addresses use
independently established inputs. Run directly on an sm_120 GPU.
"""
from pathlib import Path
import struct
import tempfile

from probe_fixed_raw_mio_return import CudaModule, load_image, native_template
from test_reschedule_cubin import tool


PRODUCERS = {
    'LDG': 'LDG.E R7,desc[{UR4,UR5}][{R8,R9}]',
    '@P0 LDG': '@P0 LDG.E.CONSTANT R7,desc[{UR4,UR5}][{R8,R9}]',
    'LDC': 'LDC R7,c[0x0][0x388]',
    'LDS': 'LDS R7,[RZ]',
    'S2R': 'S2R R7,SR_TID.X',
    'SHFL': 'SHFL.IDX PT,R7,R4,RZ,0x1f',
}
SENTINEL = 0xffffffff
CASES = [(1, 0, None), (1, 0, 0), (1, 0, 1), (1, 0, 3), (1, 1, 0), (2, 0, 0),
         (1, 0, 'depbar')]


def probe_image(template, producer, alignment, stall, end_group, waiter):
    setup = [
        'LDCU.64 {UR4,UR5},c[0x0][0x358];[3:7:{}:5:1]',
        'LDC.64 {R2,R3},c[0x0][0x380];[4:7:{}:5:1]',
        'S2R R4,SR_TID.X;[2:7:{}:5:1]',
        'IMAD.WIDE.U32 {R8,R9},R4,4,{R2,R3};[7:7:{2,4}:8:1]',
        'MOV32I R7,0xffffffff;[7:7:{}:5:1]',
        'ISETP.LT.U32.AND P0,PT,R4,16,PT;[7:7:{}:13:1]',
        'NOP;[7:7:{3}:5:1]',
    ]
    if producer == 'LDS':
        setup.extend(['STS [RZ],RZ;[7:3:{}:5:1]', 'BAR.SYNC 0;[7:7:{3}:6:1]'])
    setup.extend(['NOP;[7:7:{}:1:0]'] * alignment)
    setup.append(f'{PRODUCERS[producer]};[0:7:{{}}:{stall}:{end_group}]')
    for n, op in enumerate(['MOV R18,RZ', 'MOV R19,RZ', 'MOV R20,RZ', 'MOV R16,R7']):
        if n == 0 and waiter == 'depbar':
            setup.append('DEPBAR.LE SB0,0;[7:7:{}:4:0]')
            continue
        req = '0' if n == waiter else ''
        timing = '8:1' if n == 3 else '1:0'
        setup.append(f'{op};[7:7:{{{req}}}:{timing}]')
    # The late wait makes the store safe and cannot change the value in R16.
    setup.append('STG.E desc[{UR4,UR5}][{R8,R9}+0x100],R16;[7:7:{0}:5:1]')
    return load_image(template, setup)


def run(image, producer):
    mod = CudaModule(image)
    ptr = mod.devmem_alloc(512)
    wrong = 0
    try:
        for launch in range(3):
            values = [0x71402000 + 32 * launch + lane for lane in range(32)]
            mod.device_write(ptr, struct.pack('<32I', *values) + bytes(384))
            mod.launch('rfprobe', grid=(1,), block=(32,), args=[ptr, 0x7788], shared_mem=16)
            mod.synchronize()
            expected = {'LDG': values, '@P0 LDG': values[:16] + [SENTINEL] * 16,
                        'LDC': [0x7788] * 32, 'LDS': [0] * 32,
                        'S2R': list(range(32)), 'SHFL': [0] * 32}[producer]
            got = struct.unpack('<32I', mod.device_read(ptr + 256, 128))
            assert all(a in (b, SENTINEL) for a, b in zip(got, expected, strict=True)), (producer, got)
            wrong += sum(a != b for a, b in zip(got, expected, strict=True))
    finally:
        mod.devmem_free(ptr)
    return wrong


def main():
    with tempfile.TemporaryDirectory() as directory:
        template = native_template(Path(directory), tool('ptxas'), live_regs=32)
        print('producer  stall  END_GROUP  waiter (0 = adjacent, 3 = reader)  wrong lane values')
        for producer in PRODUCERS:
            for stall, eg, waiter in CASES:
                wrong = sum(run(probe_image(template, producer, alignment, stall, eg, waiter), producer)
                            for alignment in range(4))
                print(producer, stall, eg, waiter, wrong, flush=True)
                if eg or stall >= 2 or waiter in (1, 3, 'depbar'):
                    assert wrong == 0, (producer, stall, eg, waiter, wrong)


if __name__ == '__main__':
    main()
