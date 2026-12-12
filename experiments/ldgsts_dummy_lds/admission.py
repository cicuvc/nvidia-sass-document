"""Measure local admission under downstream backpressure on a different SMSP."""
from pathlib import Path
import statistics
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tests/asm_construct'))
from probe_lsu_downstream_sharing import source
from assembler import CudaModule, assemble


def kernel(seq, delay=32, conflict=32, prefix=48):
    src = source(prefix, conflict, delay, 0, 'lds_to_ldg')
    src = src.replace('R27, 0x4, {R10,R11}', 'R27, 0x10, {R10,R11}')
    marker = '    CS2R {R22,R23}, SR_CLOCKLO;'
    ops = []
    for i, kind in enumerate(seq):
        reg = f'R{100+i}'
        op = {
            'G': f'LDG.E.STRONG.GPU {reg}, [{{R10,R11}}]',
            'L': f'LDG.E {reg}, [{{R10,R11}}]',
            'S': f'LDS {reg}, [RZ]',
            'D': '@!PT LDS RZ, [RZ]',
            'H': f'SHFL.BFLY PT, {reg}, RZ, 0x1, 0x1f',
            'N': 'NOP',
            'W': f'STG.E.128.STRONG.GPU [{{R12,R13}}+0x{512*i+4096:x}], {{R4,R5,R6,R7}}',
            'F': f'@!PT LDG.E.STRONG.GPU {reg}, [{{R10,R11}}]',
        }[kind]
        ops.append('    ' + op + ';[7:7:{}:1:1]')
    return src.replace(marker, '\n'.join(ops+[marker]), 1)


def measure(seq, reps=9, **kwargs):
    mod = CudaModule(assemble(kernel(seq, **kwargs), strict_deps=True))
    out = mod.devmem_alloc(32)
    data = mod.devmem_alloc(65536)
    samples = []
    try:
        mod.devmem_set(data, 1, 1024)
        for _ in range(reps+1):
            mod.launch('shareprobe', grid=(1,), block=(64,), args=[out, data])
            mod.synchronize()
            f0,f1,v0,v1 = struct.unpack('<4Q', mod.device_read(out, 32))
            samples.append((v1-v0, v0-f0, f1-f0))
    finally:
        mod.devmem_free(data)
        mod.devmem_free(out)
    return tuple(statistics.median(col) for col in zip(*samples[1:]))
