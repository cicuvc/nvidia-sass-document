"""Completion waits and claim timing, including the TMA memory protocol."""
import ctypes
from dataclasses import replace
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from assembler.scheduling_profile import PROFILE
from assembler import CudaModule, import_sass, schedule_sass, verify_sass
from test_cfg_schedule import controls, rejected
from test_reschedule_cubin import dump_cubin, lift_function, load_kernel, normalize_source, replace_words, tool
from tools.tma_helper import cuTensorMapEncodeTiled


def test_profile_rules():
    src = 'LDG.E R8,[{R2,R3}]; NOP; MOV R9,R8;'
    with patch.object(PROFILE, 'req_gap', 3):
        assert sum(i.stall for i in controls(schedule_sass(src))[:2]) == 3
    with patch.object(PROFILE, 'operand_gap', 2):
        src = 'LDG.E R8,[{R2,R3}];[4:7:{}:1:0] DEPBAR.LE SB4,1;[7:7:{}:4:0]'
        rejected(lambda: verify_sass(src), 'claim to explicit wait on SB4')
    with patch.object(PROFILE, 'order', tuple(reversed(PROFILE.order))):
        c = controls(schedule_sass('LDG.E R8,[{R2,R3}]; MOV R9,R8;'))
        assert c[0].wr_sb == 5 and c[1].req_bits == {5}
    with patch.object(PROFILE, 'end_group_at', 5):
        c = controls(schedule_sass('FFMA R8,R2,R3,R4; FFMA R9,R8,R2,R3;'))
        assert (c[0].stall, c[0].yield_val) == (4, 0)


def test_fields():
    load = 'LDG.E R8,[{R2,R3}];'
    # Minimum encoded issue distance to any matching req, including a req
    # carried by an independent instruction and a redundant early wait.
    load_w1 = load + '[4:7:{}:1:0] '
    early = 'NOP;[7:7:{4}:1:0] '
    read = 'MOV R9,R8;[7:7:{}:1:0]'
    for timing in ('1:0', '1:1'):
        issued = load_w1.replace('1:0', timing)
        rejected(lambda: verify_sass(issued + early + read.replace('{}', '{4}')), 'requires 2 cycles')
        verify_sass(issued + 'NOP;[7:7:{2}:1:0] ' + early + read)
    verify_sass(load_w1.replace('1:0', '2:0') + early + read)
    # Explicit DEPBAR operands can sample at W1. Only a full drain
    # discharges the register obligation; the ordinary req stays separate.
    for op in ('DEPBAR.LE SB4,0', 'DEPBAR {4}', 'DEPBAR.ALL', 'DEPBAR.LE SB3,2,{4}'):
        bar = op + ';[7:7:{}:4:0] '
        verify_sass(load_w1 + bar + read)
        rejected(lambda: verify_sass(load_w1 + bar.replace('{}', '{4}') + read), 'requires 2 cycles')
    for limit in ('1', 'UR6'):
        bar = 'DEPBAR.LE SB4,' + limit + ';[7:7:{}:4:0] '
        rejected(lambda: verify_sass(load_w1 + bar + read), 'missing req')
        verify_sass(load_w1 + bar + read.replace('{}', '{4}'))
    # A simultaneous read claim is independent of the explicit write drain.
    dual = load + '[4:3:{}:1:0] '
    rejected(lambda: verify_sass(dual + 'DEPBAR.LE SB4,0;[7:7:{3}:4:0]'), 'claim to req on SB3')
    verify_sass(dual + 'DEPBAR.LE SB4,0,{3};[7:7:{}:4:0]')
    for field, src in [('wr_sb', 'MUFU.RCP R8,R2; MOV R9,R8;'),
                       ('rd_sb', 'STG.E [{R2,R3}],R8; MOV R8,1;')]:
        producer, waiter = controls(schedule_sass(src))
        assert producer.stall == 2 and getattr(producer, field) in waiter.req_bits

    # 87c i1314: Pg is sampled at issue; data/address still need rd_sb.
    store = '@P0 STS.128 [UR9+0x13ef0],{R4,R5,R6,R7};[7:2:{}:1:0] '
    verify_sass(store + 'ELECT P0,URZ,PT;[7:7:{}:1:0]')
    for overwrite in ('MOV R6,1;', 'UMOV UR9,0;'):
        rejected(lambda: verify_sass(store + overwrite + '[7:7:{}:1:0]'), 'missing req={SB2}')
    # 87b pingpong i1111: overwriting the old guard is legal, while
    # consuming the new PHASECHK guard still requires its write claim.
    arrive = '@!P0 SYNCS.ARRIVE.TRANS64.RED.A0TX RZ,[R2+URZ],R3;[7:1:{2}:1:0] '
    phase = 'SYNCS.PHASECHK.TRANS64.TRYWAIT P0,[R11+URZ+0x90],R0;[2:7:{}:2:0] '
    verify_sass(arrive + phase + '@!P0 MOV R9,1;[7:7:{2}:1:0]')
    rejected(lambda: verify_sass(arrive + phase + '@!P0 MOV R9,1;[7:7:{}:1:0]'),
             'missing req={SB2}')
    uniform = '@UP0 SYNCS.EXCH.64 URZ,[URZ+0x400],UR10;[5:0:{}:2:0] VOTEU.ANY UP0,PT;[7:7:{}:5:0]'
    verify_sass(uniform)
    rejected(lambda: verify_sass(uniform.replace('{}:2:0', '{}:1:0')), 'ANTI(UPRED[0])')

def schedule_tma_events(path):
    raw, = dump_cubin(str(path))
    f = import_sass(normalize_source(lift_function(raw)), controls="observed")

    def sites(opcode):
        return [inst.id for inst in f.instructions if inst.opcode == opcode]

    init_fence, arrive_fence = sites("FENCE.VIEW.ASYNC.S")
    exchange, = sites("SYNCS.EXCH.64")
    membar, = sites("MEMBAR.ALL.CTA")
    arrive, = sites("SYNCS.ARRIVE.TRANS64")
    elect, = sites("ELECT")
    transfer, = sites("UTMALDG.2D")
    poll, = sites("SYNCS.PHASECHK.TRANS64.TRYWAIT")
    branch, = sites("BRA.U.ANY")
    join, = sites("BSYNC.RECONVERGENT")
    descriptor_load = next(i for i in sites("LDCU.64") if i > exchange)
    waits = {exchange: ((init_fence, "wr_sb"),), membar: ((exchange, "wr_sb"),),
             descriptor_load: ((exchange, "rd_sb"),), arrive: ((arrive_fence, "wr_sb"),),
             branch: ((arrive, "rd_sb"),), join: ((transfer, "rd_sb"),), elect: (), poll: ()}
    g = replace(f, completion_waits=waits).schedule()
    g.verify_schedule()
    return replace_words(path.read_bytes(), load_kernel(str(path), raw.name), g.encode()), raw.name


def test_tma_gpu():
    # The archived tma_global binary predates the checked-in kernel's
    # count-1 initialization. Compile the current device code for execution.
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / 'global.cu'
        path = source.with_suffix('.cubin')
        source.write_text((ROOT / 'tests/tma_global.cu').read_text().split('int main()', 1)[0])
        subprocess.run([tool('nvcc'), '-arch=sm_120a', '-O3', '-cubin', source, '-o', path], check=True)
        rebuilt, name = schedule_tma_events(path)
        for image in (path.read_bytes(), rebuilt):
            mod = CudaModule(image)
            src, dst, desc = [mod.devmem_alloc(n) for n in (512, 128, 128)]
            try:
                buf = ctypes.create_string_buffer(128)
                assert cuTensorMapEncodeTiled(buf, 6, 2, src, [16, 16], [32, 0], [16, 8], [1, 1]) == 0
                mod.device_write(desc, buf.raw)
                for seed in range(8):
                    tile = struct.pack('<256H', *[(seed + 1) * 2633 + i * 37 for i in range(256)])
                    mod.device_write(src, tile)
                    mod.device_write(dst, b'\xae' * 128)
                    mod.launch(name, grid=(1,), block=(32,), args=[desc, dst])
                    mod.synchronize()
                    assert mod.device_read(dst, 128) == tile[:64] + b'\xae' * 64
            finally:
                for ptr in (src, dst, desc):
                    mod.devmem_free(ptr)


if __name__ == '__main__':
    test_fields()
    test_profile_rules()
    test_tma_gpu()
    print('claim timing, explicit waits and TMA event scheduling passed')
