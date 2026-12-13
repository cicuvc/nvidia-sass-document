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
from assembler import CudaModule, ScoreboardStream, import_sass, lift_native_protocol, schedule_sass, verify_sass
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

def test_elect_completion_waits():
    # ELECT is an ordinary predicate producer. An observed wait on an
    # unrelated store release does not declare a completion dependency.
    elect = 'ELECT P0,URZ,PT;'
    verify_sass(schedule_sass(elect + ' @P0 MOV R4,R2;'))
    observed = elect + '[7:7:{2}:1:0]'
    store = import_sass('STS [UR13+0xc],R2;[7:2:{}:2:0] ' + observed, native_protocol=True)
    assert not store.completion_waits and not store.native_completions
    assert not store.schedule().instructions[1].controls['req_bits']

    # The same req still carries the external producer's completion.
    fence = import_sass('FENCE.VIEW.ASYNC.S;[2:7:{}:2:0] ' + observed, native_protocol=True)
    assert fence.completion_waits[1] == ((0, 'wr_sb'),)
    scheduled = fence.schedule()
    scheduled.verify_schedule()
    producer, consumer = scheduled.instructions
    assert producer.controls['wr_sb'] in consumer.controls['req_bits']


def test_native_protocol():
    fence = 'FENCE.VIEW.ASYNC.S;[4:7:{}:2:0] '
    load = 'LDG.E R8,[{R2,R3}];[4:7:{}:2:0] '
    wait = 'MEMBAR.ALL.CTA;[7:7:{4}:2:0] '
    nop = 'NOP;[7:7:{}:1:0] '
    # A native CALL/RET wait can cover a memory effect with no visible
    # argument register. The caller imports only its own boundary wait.
    call = 'CALL.REL.NOINC #label(sub);[7:7:{4}:5:0] '
    ret = 'RET.REL.NODEC {R20,R21};[7:7:{4}:5:0] '
    sub = import_sass(load + call + 'EXIT;[7:7:{}:5:0] #def_label(sub) ' + load + ret,
                      native_protocol=True)
    assert sub.completion_waits == {1: ((0, 'wr_sb'),)}
    sub.schedule().verify_schedule()
    source = fence + load + wait
    f = import_sass(source, native_protocol=True)
    assert f.completion_waits[2] == ((0, 'wr_sb'), (1, 'wr_sb'))
    assert {(e.consumer, e.producer, e.field, e.board, e.wait) for e in f.native_completions} == {
        (2, 0, 'wr_sb', 4, 'req'), (2, 1, 'wr_sb', 4, 'req')}
    g = replace(f, instructions=tuple(replace(i, controls={}) for i in f.instructions)).schedule()
    g.verify_schedule()
    assert all(i.controls['wr_sb'] in g.instructions[2].controls['req_bits'] for i in g.instructions[:2])
    # Two dedicated streams force separate colors. Losing either wait
    # must be caught even though both producers originally claimed SB4.
    f = import_sass(fence + load + 'MEMBAR.ALL.CTA;[7:7:{4}:2:0] MOV R9,R8;[7:7:{4}:4:0]',
                    native_protocol=True)
    independent = (ScoreboardStream('fence', ((0, 'wr_sb'),), ()),
                   ScoreboardStream('load', ((1, 'wr_sb'),), ()))
    g = replace(f, scoreboard_streams=independent).schedule()
    colors = {inst.controls['wr_sb'] for inst in g.instructions[:2]}
    consumer = g.instructions[2]
    assert len(colors) == 2 and colors <= consumer.controls['req_bits']
    for sb in colors:
        bad = replace(consumer, controls=dict(consumer.controls, req_bits=consumer.controls['req_bits'] - {sb}))
        rejected(lambda: replace(g, instructions=(*g.instructions[:2], bad, *g.instructions[3:])).verify_schedule(),
                 'missing req')
    # An input event and a new claim can occupy the same native board on the
    # same instruction. An unconditional full wait retires only the old ones.
    reclaim = 'FENCE.VIEW.ASYNC.S;[4:7:{4}:2:0] '
    f = import_sass(fence + reclaim + wait, native_protocol=True)
    assert f.completion_waits == {0: (), 1: ((0, 'wr_sb'),), 2: ((1, 'wr_sb'),)}
    # Guarded waits cannot clear pending facts for other lanes.
    guarded = import_sass(fence + '@P0 NOP;[7:7:{4}:1:0] ' + wait, native_protocol=True)
    assert guarded.completion_waits[1] == guarded.completion_waits[2] == ((0, 'wr_sb'),)
    # Same board on either diamond arm, plus an event reaching the header
    # on the backedge. No dependence on linear instruction order.
    source = ('#def_label(head) ' + wait + '@P0 BRA #label(right);[7:7:{}:5:1] ' + fence +
              'BRA #label(join);[7:7:{}:5:1] #def_label(right) ' + load +
              '#def_label(join) @P1 BRA #label(head);[7:7:{}:5:1] ' + wait)
    f = import_sass(source, native_protocol=True)
    assert f.completion_waits[0] == f.completion_waits[6] == ((2, 'wr_sb'), (4, 'wr_sb'))
    f.schedule().verify_schedule()
    # Keep caller edges and deduplicate those also present in the input.
    f = import_sass(fence + nop + wait, native_protocol=True,
                    completion_waits={1: ((0, 'wr_sb'),), 2: ((0, 'wr_sb'),)})
    assert f.completion_waits[1] == f.completion_waits[2] == ((0, 'wr_sb'),)
    # Explicit zero drain needs completion before the operand site even
    # if the ordinary claim is later assigned a different physical board.
    f = import_sass(fence + 'DEPBAR {4};[7:7:{}:4:0] ' + wait, native_protocol=True)
    assert f.completion_waits == {0: (), 1: ((0, 'wr_sb'),)}
    assert f.native_completions[0].wait == 'operand'
    f.schedule().verify_schedule()
    # LE 1 preserves outstanding claims. A subsequent ordinary full wait
    # belongs to the same stream and must survive recoloring.
    for producer in (fence, 'LDGDEPBAR;[4:7:{}:2:0] '):
        f = import_sass(producer + 'DEPBAR.LE SB4,1;[7:7:{}:4:0] ' + wait, native_protocol=True)
        stream, = f.scoreboard_streams
        assert (stream.claims, stream.waits, stream.full_waits) == (((0, 'wr_sb'),), (1,), (2,))
        g = f.schedule()
        g.verify_schedule()
        assert g.instructions[1].controls['req_bits'] == set()
        assert g.instructions[1].slots['sbidx'] in g.instructions[2].controls['req_bits']
    rejected(lambda: import_sass(fence + 'NOP;', native_protocol=True), 'missing controls')


def schedule_tma_events(path):
    raw, = dump_cubin(str(path))
    f = import_sass(normalize_source(lift_function(raw)), controls="observed")

    def sites(opcode):
        return [inst.id for inst in f.instructions if inst.opcode == opcode]

    init_fence, arrive_fence = sites("FENCE.VIEW.ASYNC.S")
    exchange, = sites("SYNCS.EXCH.64")
    membar, = sites("MEMBAR.ALL.CTA")
    arrive, = sites("SYNCS.ARRIVE.TRANS64")
    transfer, = sites("UTMALDG.2D")
    poll, = sites("SYNCS.PHASECHK.TRANS64.TRYWAIT")
    branch, = sites("BRA.U.ANY")
    join, = sites("BSYNC.RECONVERGENT")
    descriptor_load = next(i for i in sites("LDCU.64") if i > exchange)
    waits = {exchange: ((init_fence, "wr_sb"),), membar: ((exchange, "wr_sb"),),
             descriptor_load: ((exchange, "rd_sb"),), arrive: ((arrive_fence, "wr_sb"),),
             branch: ((arrive, "rd_sb"),), join: ((transfer, "rd_sb"),), poll: ()}
    g = replace(f, completion_waits=waits).schedule()
    g.verify_schedule()
    inferred = lift_native_protocol(f)
    assert (exchange, "wr_sb") in inferred.completion_waits[membar]
    assert (transfer, "rd_sb") in inferred.completion_waits[join]
    automatic = inferred.schedule()
    automatic.verify_schedule()
    original = path.read_bytes()
    section = load_kernel(str(path), raw.name)
    return [original, replace_words(original, section, g.encode()),
            replace_words(original, section, automatic.encode())], raw.name


def test_tma_gpu():
    # The archived tma_global binary predates the checked-in kernel's
    # count-1 initialization. Compile the current device code for execution.
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / 'global.cu'
        path = source.with_suffix('.cubin')
        source.write_text((ROOT / 'tests/tma_global.cu').read_text().split('int main()', 1)[0])
        subprocess.run([tool('nvcc'), '-arch=sm_120a', '-O3', '-cubin', source, '-o', path], check=True)
        images, name = schedule_tma_events(path)
        for image in images:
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
    test_elect_completion_waits()
    test_native_protocol()
    test_fields()
    test_profile_rules()
    test_tma_gpu()
    print('claim timing, explicit waits and TMA event scheduling passed')
