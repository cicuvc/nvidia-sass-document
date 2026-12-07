"""Hard scoreboard and timing constraints, including the TMA memory protocol."""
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
from assembler import CudaModule, assemble_flat, import_sass, schedule_sass, verify_sass
from assembler import sass_schedule
from test_cfg_schedule import controls, rejected
from test_reschedule_cubin import CONTROL, dump_cubin, lift_function, load_kernel, normalize_source, replace_words, tool
from tools.tma_helper import cuTensorMapEncodeTiled


def test_profile_rules():
    # A larger target gap reaches across an intervening instruction. The
    # allocator must repair a free stall while preserving both pinned fields.
    src = 'LDG.E R8,[{R2,R3}];[4:7:{}:1:0] NOP;[7:7:{}:?:0] MOV R9,R8;[7:7:{4}:1:0]'
    with patch.object(PROFILE, 'req_gap', 3):
        assert controls(schedule_sass(src))[1].stall == 2
        rejected(lambda: verify_sass(src.replace('?:0', '1:0')), 'requires 3 cycles')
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
    c = controls(schedule_sass(load + 'MOV R9,R8;[?:?:{5}:?:?]'))
    assert c[0].wr_sb == 5 and c[1].req_bits == {5}

    # Minimum encoded issue distance to any matching req, including a req
    # carried by an independent instruction and a redundant early wait.
    load_w1 = load + '[4:7:{}:1:0] '
    early = 'NOP;[7:7:{4}:1:0] '
    read = 'MOV R9,R8;[7:7:{}:1:0]'
    for timing in ('1:0', '1:1'):
        pinned = load_w1.replace('1:0', timing)
        rejected(lambda: verify_sass(pinned + early + read.replace('{}', '{4}')), 'requires 2 cycles')
        verify_sass(pinned + 'NOP;[7:7:{2}:1:0] ' + early + read)
    verify_sass(load_w1.replace('1:0', '2:0') + early + read)
    padded = schedule_sass(load_w1.replace('1:0', '?:0') + early + read)
    assert controls(padded)[0].stall == 2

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
    from_depbar = schedule_sass(load + '[?:7:{}:1:0] DEPBAR.LE SB4,0;[7:7:{}:4:0] ' + read)
    assert controls(from_depbar)[0].wr_sb == 4
    # A simultaneous read claim is independent of the explicit write drain.
    dual = load + '[4:3:{}:1:0] '
    rejected(lambda: verify_sass(dual + 'DEPBAR.LE SB4,0;[7:7:{3}:4:0]'), 'claim to req on SB3')
    verify_sass(dual + 'DEPBAR.LE SB4,0,{3};[7:7:{}:4:0]')
    for field, src in [('wr_sb', 'MUFU.RCP R8,R2; MOV R9,R8;'),
                       ('rd_sb', 'STG.E [{R2,R3}],R8; MOV R8,1;')]:
        producer, waiter = controls(schedule_sass(src))
        assert producer.stall == 2 and getattr(producer, field) in waiter.req_bits

    source = load + '[4:7:?:?:?] NOP; MOV R9,R8;[?:?:{}:?:?]'
    out = schedule_sass(source)
    assert controls(out)[1].req_bits == {4} and not controls(out)[2].req_bits
    assert assemble_flat(source, auto_schedule=True) == assemble_flat(out)
    assert schedule_sass(out) == out

    c = controls(schedule_sass('STG.E [{R2,R3}],R8;[?:3:?:?:?] MOV R8,1;'))
    assert c[0].rd_sb == 3 and 3 in c[1].req_bits
    c = controls(schedule_sass('FFMA R8,R2,R3,R4; NOP;[?:?:?:1:0] FFMA R9,R8,R2,R3;'))
    assert [v.stall for v in c[:2]] == [3, 1]
    typed = 'NOP;  [7:7:{}:5:0:0] // keep this bracket\n NOP;'
    assert schedule_sass(typed).startswith(typed)
    for src, reason in [
        (load + '[4:?:?:?:?] MOV R9,R8;[?:?:{}:?:?]', 'path (0, 1)'),
        (load + '[7:?:?:?:?] MOV R9,R8;', 'missing wr_sb claim'),
        ('FFMA R8,R2,R3,R4;[?:?:?:1:?] FFMA R9,R8,R2,R3;', 'requires 4 cycles'),
        ('NOP;[?:?:?:12:0]', 'encoding limit'),
        ('NOP;[0:?:?:?:?]', 'unsupported pinned wr_sb'),
        ('NOP;[6:?:?:?:?]', 'invalid pinned wr_sb'),
        ('NOP;[?:?:{6}:?:?]', 'invalid pinned req_bits'),
        ('NOP;[7:7:{}:1:0:1]', 'batch_t'),
        ('FENCE.VIEW.ASYNC.S;', 'memory protocol'),
    ]:
        rejected(lambda: schedule_sass(src), reason)

    # A prior unrelated wait does not discharge the first LDC read. Waiting
    # at the first MOV covers the second MOV's locked empty mask.
    ldc = ('LDC R8,c[0x0][0x380];[3:?:?:?:?] NOP;[?:?:{3}:?:?] '
           'MOV R2,R8; MOV R3,R8;[?:?:{}:?:?]')
    assert 3 in controls(schedule_sass(ldc))[2].req_bits

    # Unlike the ordinary completion wait, each first LDC word access
    # must be able to wait for the chosen color even across free NOPs.
    words = ('LDC.64 {R8,R9},c[0x0][0x380]; NOP; '
             'MOV R2,R8;[?:?:{1,4}:?:?] NOP; MOV R3,R9;[?:?:{2,4}:?:?]')
    with patch.object(sass_schedule, 'schedule_pinned', wraps=sass_schedule.schedule_pinned) as solver:
        out = schedule_sass(words)
        assert all(call.kwargs.get('batch_claims') for call in solver.call_args_list)
    verify_sass(out)
    assert controls(out)[0].wr_sb == 4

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

    # Both arms constrain the unassigned claim; only SB4 is common.
    diamond = (load + ' @P0 BRA #label(alt);[?:?:{}:?:?] MOV R9,R8;[?:?:{2,4}:?:?] EXIT; '
               '#def_label(alt) MOV R11,R8;[?:?:{4,5}:?:?] EXIT;')
    out = schedule_sass(diamond)
    verify_sass(out)
    assert controls(out)[0].wr_sb == 4
    loop = '#def_label(top) MOV R4,R8; S2R R8,SR_CTAID.X;[3:?:?:?:?] @P0 BRA #label(top); EXIT;'
    c = controls(schedule_sass(loop))
    assert 3 in c[0].req_bits

    # Reach the 6-bit count limit without a register conflict.
    stores = 'STG.E [{R2,R3}],R8;[7:3:?:?:?] ' * 64
    c = controls(schedule_sass(stores))
    assert any(3 in item.req_bits for item in c[1:]) and all(item.rd_sb == 3 for item in c)
    rejected(lambda: schedule_sass(stores.replace('[7:3:?', '[7:3:{}')), 'capacity exceeded')
    copy = 'LDGSTS.E.32 [R30],desc[{UR4,UR5}][{R6,R7}]; '
    c = controls(schedule_sass(copy + 'LDGDEPBAR;[5:7:?:?:?] LDS R8,[R30];'))
    assert c[1].wr_sb == 5 and all(5 in i.req_bits for i in c[1:])
    rejected(lambda: schedule_sass(copy + 'LDGDEPBAR;[5:7:?:?:?] LDS R8,[R30];[?:?:{}:?:?]'),
             'copy-group')


def pin_protocol(path):
    raw, = dump_cubin(str(path))
    section = load_kernel(str(path), raw.name)
    body = normalize_source(lift_function(raw)).splitlines()[1:-1]
    assert assemble_flat('\n'.join(body)) == section.words
    source = []
    for line in body:
        op, sep, bracket = line.partition(';[')
        if sep:
            line = op + ';'
            tokens = op.split()
            mnemonic = tokens[int(tokens[0].startswith('@'))]
            if mnemonic.split('.')[0] in {'FENCE', 'SYNCS', 'MEMBAR', 'ELECT', 'UTMALDG'}:
                wr, rd, req = bracket.split(':')[:3]
                # Let the checker protect the late address read and the poll
                # loop's back edge as well as the programmer's protocol.
                if 'PHASECHK' in mnemonic:
                    rd = '?'
                    if req == '{}':
                        req = '?'
                stall = bracket.split(':')[3] if mnemonic == 'UTMALDG.2D' else '?'
                line += f'[{wr}:{rd}:{req}:{stall}:?]'
        source.append(line)
    explicit = schedule_sass('\n'.join(source))
    verify_sass(explicit)
    words = assemble_flat(explicit)
    assert len(words) == len(section.words) and words != section.words
    assert all(a == c and not ((b ^ d) & ~CONTROL)
               for (a, b), (c, d) in zip(words, section.words))
    return replace_words(path.read_bytes(), section, words), raw.name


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
    with patch('assembler.sass_schedule.schedule_pinned', side_effect=AssertionError):
        g = replace(f, completion_waits=waits).schedule()
    g.verify_schedule()
    assert not any(i.pins for i in g.instructions)
    return replace_words(path.read_bytes(), load_kernel(str(path), raw.name), g.encode())


def test_tma_gpu():
    # The archived tma_global binary predates the checked-in kernel's
    # count-1 initialization. Compile the current device code for execution.
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / 'global.cu'
        path = source.with_suffix('.cubin')
        source.write_text((ROOT / 'tests/tma_global.cu').read_text().split('int main()', 1)[0])
        subprocess.run([tool('nvcc'), '-arch=sm_120a', '-O3', '-cubin', source, '-o', path], check=True)
        rebuilt, name = pin_protocol(path)
        for image in (path.read_bytes(), rebuilt, schedule_tma_events(path)):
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
    for path in sorted((ROOT / 'tests').glob('tma_*.cubin')):
        pin_protocol(path)
    test_tma_gpu()
    print('pinned_schedule: control fields, CFG, copy groups, cubin round trips and TMA launches passed')
