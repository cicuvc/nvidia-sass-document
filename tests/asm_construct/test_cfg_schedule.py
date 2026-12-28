"""Cross-block sm_120 scheduling and independent checks of corrupted controls."""
import os
import re
import struct
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import (CudaModule, ScoreboardStream, assemble_flat, assemble_kernel, import_sass, parse_sass,
                       schedule_sass, verify_sass)
from assembler.cfg_schedule import ShortGap
from assembler.event_schedule import _repair_paths
from assembler.operand import Sched


def change(source, index, field, value):
    brackets = list(re.finditer(r';\[([^\]]+)\]', source))
    m = brackets[index]
    fields = m[1].split(':')
    fields[field] = value
    return source[:m.start(1)] + ':'.join(fields) + source[m.end(1):]


def rejected(call, message):
    try:
        call()
    except ValueError as exc:
        assert message in str(exc), str(exc)
    else:
        raise AssertionError(f'expected {message}')


def controls(s):
    return [i.sched for i in parse_sass(s) if i.mnemonic != '_label_']


def test_tuple_backedge_gaps():
    # HMMA consumes four words, overwritten by two IMAD.WIDE instructions
    # on the next iteration. Both WARs can share the same branch stall.
    near = ShortGap((3, 4, 5, 6, 7, 0), 8, 'ANTI low pair')
    far = ShortGap((*near.path, 1), 8, 'ANTI high pair')
    for gaps in ([near, far], [far, near]):
        controls = [Sched() for _ in range(8)]
        _repair_paths(gaps, controls, [15] * len(controls), None)
        assert [c.stall for c in controls] == [1] * 7 + [4]


def test_late_read_overwrites():
    # The prologue's stack base survives the loop without a release claim.
    src = schedule_sass('MOV R1, R0; #def_label(L) STL [R1], RZ; @P0 BRA #label(L); EXIT;')
    verify_sass(src)
    assert controls(src)[1].rd_sb == 7

    # Moving the write to the loop header makes it a hazard on the next
    # iteration. A later overwrite of any late source also needs a claim.
    for index, body in [
        (1, '#def_label(L) MOV R1, R0; STL [R1], RZ; @P0 BRA #label(L); EXIT;'),
        (0, 'STL [R1], RZ; MOV R1, R0; EXIT;'),
        (0, 'STL [R1], R2; MOV R2, R0; EXIT;'),
    ]:
        src = schedule_sass(body)
        verify_sass(src)
        assert controls(src)[index].rd_sb < 6
        rejected(lambda: verify_sass(change(src, index, 1, '7')), 'missing rd_sb claim')


def test_calls():
    from assembler.sass_cfg import machine_control_flow
    # A local target, including an explicitly supplied register target, has
    # the same calling convention as an external target. Its body is opaque.
    body = ('#def_label(helper) LDG.E R9,[{R2,R3}];[4:7:{}:7:0] '
            'RET.REL.NODEC {R20,R21};[7:7:{4}:5:0]')
    for call, targets in [('CALL.REL.NOINC #label(helper)', None),
                          ('@P1 CALL.ABS.NOINC {R10,R11}', {1: ['helper']})]:
        src = f'LDG.E R8,[{{R2,R3}}]; {call}; MOV R7,R9; EXIT; ' + body
        f = import_sass(src, indirect_targets=targets)
        cfg = machine_control_flow(f, 'require')
        assert cfg.reachable == {0, 1, 2, 3} and cfg.successors[1] == (2,)
        assert cfg.opaque_calls == {1}
        scheduled = f.schedule(reuse=True)
        scheduled.verify_schedule()
        c = [i.complete_controls() for i in scheduled.instructions]
        assert c[0].wr_sb < 6 and c[1].req_bits == c[2].req_bits == set(range(6))
        assert scheduled.encode()[4:] == assemble_flat(body)

    reconverge = import_sass("CALL.ABS.NOINC {R10,R11}; BSYNC B0; MOV R7,R9; EXIT;")
    c = [i.complete_controls() for i in reconverge.schedule().instructions]
    assert c[2].req_bits == set(range(6))
    rejected(lambda: schedule_sass('CALL.REL.NOINC #label(s); EXIT; #def_label(s) MOV R0,R6;'),
             'supply controls for code outside the caller CFG')

    opaque = ("LDG.E R8,[{R2,R3}]; CALL.ABS.NOINC {R10,R11}; "
              "@P0 MOV R7,R9; EXIT;")
    out = schedule_sass(opaque)
    verify_sass(out)
    c = controls(out)
    assert c[0].wr_sb < 6 and c[0].rd_sb < 6 and c[0].stall >= 2
    assert all(v.req_bits == set(range(6)) for v in c[1:3])
    assert c[1].stall >= 9  # CALL -> possible first RPCMOV in the callee
    rejected(lambda: verify_sass(change(out, 0, 0, '7')), 'missing wr_sb')
    rejected(lambda: verify_sass(change(out, 2, 2, '{}')), 'drain')
    f = import_sass(src, relocated_instructions=[1])
    cfg = machine_control_flow(f, 'require')
    assert cfg.opaque_calls == {1} and cfg.drains == {1} and cfg.reachable == {0, 1, 2, 3}
    assert f.schedule().instructions[1].controls['req_bits'] == set(range(6))


def test_flow():
    diamond = '''
        LDG.E R8,[{R2,R3}];
        @P0 BRA #label(short);
        MOV R7,R8;
        BRA #label(join);
        #def_label(short)
        NOP;
        #def_label(join)
        MOV R9,R8;
    '''
    out = schedule_sass(diamond)
    verify_sass(out)
    c = controls(out)
    assert c[0].wr_sb in c[2].req_bits & c[5].req_bits
    rejected(lambda: verify_sass(change(out, 5, 2, '{}')), 'path (0, 1, 4, 5)')
    assert assemble_flat(out) == assemble_flat(diamond, auto_schedule=True)

    # cuBLAS BF16 epilogue: a later LDC waits and reclaims the pointer
    # load's SB. LEA still needs a direct wait when it uses the high word.
    ptr = ('@P0 BRA #label(load); NOP; #def_label(load) '
           'LDC.64 {R14,R15}, c[0x0][0x380]; LDC R2,c[0x0][0x388]; '
           'LEA R9,R15,R8,0x2; EXIT;')
    out = schedule_sass(ptr)
    c = controls(out)
    assert c[3].wr_sb == 7 and c[2].wr_sb in c[4].req_bits
    # Also verify the native pattern in which the second LDC reclaims the board.
    out = change(change(change(out, 2, 0, '0'), 3, 0, '0'), 3, 2, '{0}')
    out = change(change(out, 2, 3, '2'), 4, 2, '{0}')
    out = change(out, 3, 3, '2')
    verify_sass(out)
    rejected(lambda: verify_sass(change(out, 4, 2, '{}')), 'path (2, 3, 4)')

    loop = '#def_label(top) MOV R4,R8; S2R R8,SR_CTAID.X; @P0 BRA #label(top); EXIT;'
    out = schedule_sass(loop)
    assert controls(out)[1].wr_sb in controls(out)[0].req_bits
    rejected(lambda: verify_sass(change(out, 1, 0, '7')), 'missing wr_sb claim')
    rejected(lambda: verify_sass(change(out, 0, 2, '{}')), 'path (1, 2, 0)')
    kernel = '#fn k() {\n' + change(out, 1, 0, '7') + '\n}'
    rejected(lambda: assemble_kernel(kernel, strict_deps=True), 'missing_wr_sb')

    # Both BAR -> BRA and BRA -> LDS are MIO reissues, even across blocks.
    pipe = ('BAR.SYNC.DEFER_BLOCKING 0; @P0 BRA #label(end); LDS R1,[R2]; '
            '#def_label(end) MOV R3,1;')
    out = schedule_sass(pipe)
    assert [item.stall for item in controls(out)[:2]] == [6, 5]
    rejected(lambda: verify_sass(change(out, 0, 3, '5')), 'PIPE(mio) BAR -> BRA')
    rejected(lambda: verify_sass(change(out, 1, 3, '4')), 'PIPE(mio) BRA -> LDS')
    out = schedule_sass('@P0 BRA #label(end); MOV R3,1; #def_label(end) LDS R1,[R2];')
    assert controls(out)[0].stall == 5
    rejected(lambda: verify_sass(change(out, 0, 3, '4')), 'on path (0, 2)')

    out = schedule_sass('BAR.SYNC 0; CS2R {R12,R13},SR_CLOCKLO;')
    rejected(lambda: verify_sass(change(out, 0, 3, '5')), 'minimum stall 6')
    # trans_4d needs all six cycles before the store, even with a later flush.
    out = schedule_sass('BAR.SYNC.DEFER_BLOCKING 0; UTMASTG.1D [UR8],[UR16]; UTMACMDFLUSH;')
    assert controls(out)[0].stall == 6
    rejected(lambda: verify_sass(change(out, 0, 3, '5')), 'PIPE(mio) BAR -> UTMASTG')
    split = ('BAR.SYNC.DEFER_BLOCKING 0;[7:7:{}:1:0] UIADD3 UR1,UR2,URZ,URZ;[7:7:{}:5:1] '
             'UTMASTG.1D [UR8],[UR16];[7:7:{}:1:0]')
    verify_sass(split)
    rejected(lambda: verify_sass(change(split, 1, 3, '4')), 'has 5 on path (0, 1, 2)')
    out = schedule_sass('MOV.64 {R2,R3},{R4,R5}; FFMA R9,R10,R11,R12;')
    rejected(lambda: verify_sass(change(out, 0, 3, '1')), 'PIPE(fixed) MOV -> FFMA')

    # Accesses below BSYNC execute even if BSSY's encoded target is elsewhere.
    out = schedule_sass('BSSY B0,#label(end); @P0 BRA #label(sync); NOP; '
                        '#def_label(sync) BSYNC B0; MOV R4,1; #def_label(end) MOV R5,R4;')
    assert controls(out)[4].stall == 6
    rejected(lambda: verify_sass(change(out, 4, 3, '1')), 'TRUE(GPR[4])')

    mma = ('HMMA.16816.F32.BF16 {R16,R17,R18,R19}, {R4,R5,R6,R7}, '
           '{R8,R9}, {R12,R13,R14,R15};')
    # Irreducible SCC: the entry jumps to B or enters A. B's definition
    # returns to A's consumer at a lower PC; the path excludes the exit.
    src = ('@P0 BRA #label(B); #def_label(A) MOV R30,R19; '
           '@P2 BRA #label(done); #def_label(B) ' + mma +
           ' BRA #label(A); #def_label(done) EXIT;')
    out = schedule_sass(src)
    verify_sass(out)
    c = controls(out)
    assert c[3].stall + c[4].stall >= 28
    broken = change(change(out, 3, 3, '1'), 4, 3, '5')
    rejected(lambda: verify_sass(broken), 'path (3, 4, 1)')
    # One arm bypasses the consumer/drain. Repeated dynamic claims by one
    # static producer must wait on that cycle as well.
    src = ('@P0 BRA #label(B); #def_label(A) MOV R30,R8; '
           '#def_label(B) S2R R8,SR_CTAID.X; @P1 BRA #label(B); '
           '@P2 BRA #label(A); EXIT;')
    out = schedule_sass(src)
    rejected(lambda: verify_sass(change(out, 2, 2, '{}')), 'path (2, 3, 2)')

    src = 'BRX {R4,R5},0; MOV R8,1; #def_label(dst) EXIT;'
    rejected(lambda: schedule_sass(src), 'requires in-kernel indirect_targets')
    drain = schedule_sass(src, indirect_policy='drain')
    verify_sass(drain, indirect_policy='drain')
    assert set(range(6)) == controls(drain)[0].req_bits
    assert (assemble_flat(src, auto_schedule=True, indirect_policy='drain')
            == assemble_flat(drain))
    drained_kernel = assemble_kernel(
        '#fn k() { S2R R4,SR_CTAID.X; BRX {R4,R5},0; EXIT; }',
        auto_schedule=True, strict_deps=True, indirect_policy='drain')
    assert len(drained_kernel.encoded) == 3
    rejected(lambda: schedule_sass(src, indirect_policy='unknown'),
             'unsupported indirect policy')
    targets = {0: ['dst']}
    out = schedule_sass(src, indirect_targets=targets)
    verify_sass(out, indirect_targets=targets)
    assert assemble_flat(src, auto_schedule=True, indirect_targets=targets) == assemble_flat(out)
    rejected(lambda: schedule_sass('BRA 1; EXIT;'), 'unaligned')
    rejected(lambda: schedule_sass('BRA 32; EXIT;'), 'invalid in-kernel')
    rejected(lambda: schedule_sass('#def_label(x) NOP; #def_label(x) EXIT;'), 'duplicate label')

    # A predicated early EXIT leaves a live fall-through path.
    src = 'LDG.E R8,[{R2,R3}]; @P0 EXIT; MOV R9,R8; EXIT;'
    out = schedule_sass(src)
    assert controls(out)[0].wr_sb in controls(out)[2].req_bits
    # Late read -> overwrite and outstanding write -> overwrite on backedges.
    for src, field in [
        ('#def_label(t) MOV R8,0; STG.E [{R2,R3}],R8; @P0 BRA #label(t); EXIT;', 'rd_sb'),
        ('#def_label(t) MOV R8,0; LDG.E R8,[{R2,R3}]; @P0 BRA #label(t); EXIT;', 'wr_sb'),
    ]:
        out = schedule_sass(src)
        assert getattr(controls(out)[1], field) in controls(out)[0].req_bits
        rejected(lambda: verify_sass(change(out, 0, 2, '{}')), 'on path (1, 2, 0)')

    copy = 'LDGSTS.E.32 [R30],desc[{UR4,UR5}][{R6,R7}]; '
    out = schedule_sass(copy + '@!PT LDGDEPBAR; DEPBAR.LE SB0,1; LDS R10,[R30];')
    assert controls(out)[1].wr_sb == 0
    assert controls(out)[1].stall == 1 and not controls(out)[2].req_bits
    assert all(0 not in c.req_bits for c in controls(out))
    assert controls(out)[2].stall >= 4
    rejected(lambda: verify_sass(change(out, 2, 3, '1')), 'minimum stall 4')
    # Shared aliasing is a caller contract. These two tiles are disjoint.
    verify_sass(schedule_sass(copy + 'STS [R30+0x100], R9;'))
    c = controls(schedule_sass(copy + 'MOV R6,42; LDGDEPBAR; DEPBAR.LE SB0,0;'))
    assert c[0].rd_sb in c[1].req_bits and c[0].rd_sb != c[2].wr_sb
    # A CBU guard needs a variable predicate. BSYNC's encoded req field
    # lacks a wait rule, so use the intervening NOP as the wait carrier.
    varpred = 'LDG.E P0,R8,[{R2,R3}]; '
    out = schedule_sass(varpred + 'NOP; @P0 BSYNC B0; EXIT;')
    assert controls(out)[0].wr_sb in controls(out)[1].req_bits
    rejected(lambda: schedule_sass(varpred + '@P0 BSYNC B0; EXIT;'), 'add an intervening')

    fence = 'FENCE.VIEW.ASYNC.S; SYNCS.EXCH.64 URZ,[UR6],UR8;'
    out = schedule_sass(fence, completion_waits={1: ((0, "wr_sb"),)})
    assert controls(out)[0].stall >= 2
    rejected(lambda: verify_sass(change(out, 0, 3, '1')), 'claim to req on SB')

    # 87a i306 -> i307 -> i2791. The producer's inputs have been
    # collected when its predicate is consumed, even on the taken path.
    phase = 'SYNCS.PHASECHK.TRANS64.TRYWAIT P0,[R2+URZ+0x90],R3;'
    poll = (phase + ' @!P0 BRA #label(spin); MOV R2,1; EXIT; '
            '#def_label(spin) ' + phase + ' EXIT;')
    out = schedule_sass(poll, completion_waits={0: (), 4: ()})
    verify_sass(out)
    assert controls(out)[0].wr_sb in controls(out)[1].req_bits and controls(out)[0].stall >= 2
    rejected(lambda: verify_sass(change(out, 1, 2, '{}')), 'SB')
    rejected(lambda: verify_sass(change(out, 0, 3, '1')), 'requires 2 cycles')
    # EXIT's measured req support is specifically for its exec operand.
    end = phase + ' @P0 EXIT; MOV R2,1; EXIT;'
    out = schedule_sass(end, completion_waits={0: ()})
    assert controls(out)[0].wr_sb in controls(out)[1].req_bits
    verify_sass(out)
    # Reusing an address register before the first guard use needs an actual
    # completion wait on an available claim.
    early = phase + ' MOV R2,1; @P0 MOV R8,1;[7:7:{1}:5:0] EXIT;'
    out = schedule_sass(early, completion_waits={0: ()})
    assert controls(out)[1].req_bits
    rejected(lambda: verify_sass(change(out, 1, 2, '{}')), 'SYNCS -> MOV')
    # A previously issued unrelated write on SB1 cannot be discharged
    # by the new predicate writer's adjacent guarded wait on the same SB.
    shared = ('LDG.E R9,[{R4,R5}];[1:7:{}:5:0] ' + phase +
              '[1:7:{}:2:0] @!P0 BRA #label(done);[7:7:{1}:5:0] '
              'MOV R8,R9;[7:7:{}:5:0] #def_label(done) EXIT;[7:7:{}:5:0]')
    rejected(lambda: verify_sass(shared), 'LDG -> MOV')
    # A wait guarded by a different predicate keeps the claim live.
    different = (phase + '[1:7:{}:2:0] @!P1 BRA #label(spin);[7:7:{1}:5:0] '
                 'EXIT;[7:7:{}:5:0] #def_label(spin) ' + phase +
                 '[1:7:{}:2:0] EXIT;[7:7:{}:5:0]')
    rejected(lambda: verify_sass(different), 'SYNCS -> SYNCS')

    # A named cache completion is live even when the load discards its GPR.
    cache = schedule_sass('LDG.E RZ,[{R2,R3}]; CCTL.IVALL;')
    assert controls(cache)[0].wr_sb in controls(cache)[1].req_bits
    rejected(lambda: verify_sass(change(cache, 1, 2, '{}')), 'cache_read')

    # An independent instruction may separate the definition and its exec use.
    spaced = phase + '[1:7:{}:2:0] MOV R7,1;[7:7:{}:2:0] @P0 EXIT; MOV R2,1; EXIT;'
    out = schedule_sass(spaced, completion_waits={0: ()})
    assert controls(out)[0].wr_sb in controls(out)[2].req_bits
    rejected(lambda: verify_sass(change(out, 2, 2, '{}')), 'SYNCS -> EXIT')

    # RPC write -> read carries a configured 17-cycle issue requirement.
    src = 'RPCMOV.32 Rpc.LO,R1; NOP; NOP; RPCMOV.32 R2,Rpc.LO;'
    out = schedule_sass(src)
    verify_sass(out)
    c = controls(out)
    assert c[0].stall + c[1].stall + c[2].stall >= 17


def test_variant_horizon():
    # Same mnemonic, connector, conditions and word on both sides. The
    # base gap fits; only the selected pair requires 12 cycles. Neither
    # endpoint may be collapsed into its other variant in the CFG index.
    from unittest.mock import patch
    from assembler import import_sass
    from assembler.catalog_v2 import sm120_backend
    from assembler.cfg_schedule import fixed_gaps
    from assembler.operand import Sched
    from assembler.sass_cfg import machine_control_flow
    from assembler.sass_dependencies import machine_operation
    from assembler.sass_latencies import model_for
    from assembler.scheduling_profile import PROFILE, ResourceGap

    f = import_sass("FFMA R8,R0,R1,R2; FFMA R8,R0,R1,R2; "
                    "FFMA R9,R8,R1,R2; FFMA R10,R8,R1,R2;")
    model = model_for(sm120_backend()[0].db)
    ops = [machine_operation(i, m, model) for i, m in zip(f.instructions, f._matches())]
    ops[0] = replace(ops[0], variant='other_writer')
    ops[3] = replace(ops[3], variant='other_reader')
    rule = ResourceGap('TRUE', 'GPR', 'FFMA', 'FFMA', 'Rd', 'Ra', 12,
                       ops[1].variant, ops[2].variant, 8)
    cfg = machine_control_flow(f, 'require')
    with patch.object(PROFILE, 'resource_gaps', (rule,)):
        gaps = list(fixed_gaps(ops, cfg, [Sched(stall=8) for _ in ops], model))
        assert [(g.path, g.required) for g in gaps] == [((1, 2), 12)]


def test_uniform_branch_does_not_narrow_lane_predicate():
    source = ('@P0 BRA.U.ANY #label(target); BRA #label(end); '
              '#def_label(target) @!P0 MOV R8,33; #def_label(end) STG.E [{R4,R5}],R8;')
    out = schedule_sass(source)
    rejected(lambda: verify_sass(change(out, 2, 3, '1')), 'GPR[8]')


def test_unrolled_paths():
    # Independent oracle: execute both successors, unroll the small CFG and
    # apply the original straight-line dependency builder to each full trace.
    from assembler import _make_matcher_encoder
    from assembler.sass_dependencies import bind_instruction, dependency_graph
    from assembler.sass_latencies import sm120_model

    src = ('@P0 BRA 32; MOV R8,R7; UMOV UR8,1; '
           'FFMA R7,R8,R2,R3; @P1 BRA -64; UMOV UR7,UR8; '
           'UISETP.EQ.AND UP0,UPT,UR7,UR8,UPT; @UP0 UMOV UR8,2; '
           '@P2 BRA -112; EXIT;')
    # Physical PCs 0 -> 3 or 1, 4 -> 1 or 5, 8 -> 2 or 9.
    successors = [(3, 1), (2,), (3,), (4,), (1, 5), (6,), (7,), (8,), (2, 9), ()]
    insts = parse_sass(schedule_sass(src))
    m, _ = _make_matcher_encoder()
    model = sm120_model()
    ops = [bind_instruction(inst, m.match(inst), m.db, model) for inst in insts]
    pending = [(0,)]
    paths = 0
    while pending:
        trace = pending.pop()
        if len(trace) < 24 and successors[trace[-1]]:
            pending.extend(trace + (j,) for j in successors[trace[-1]])
            continue
        paths += 1
        issues = [0]
        for pc in trace:
            issues.append(issues[-1] + insts[pc].sched.stall)
        for edge in dependency_graph([ops[i] for i in trace], model):
            assert issues[edge.after] - issues[edge.before] >= edge.cycles, (trace, edge)
    assert paths > 50


GPU_SOURCE = '''#fn k(buf<8>) {
    LDC.64 {R2,R3}, #param(buf);
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);
    S2R R8, SR_TID.X;
    IMAD.WIDE.U32 {R6,R7}, R8, 4, {R2,R3};
    ISETP.LT.U32.AND P0, PT, R8, 16, PT;
    BSSY B0, #label(join);
    @P0 BRA #label(load);
    MOV R10, 99;
    BRA #label(sync);
#def_label(load)
    LDG.E R10, desc[{UR4,UR5}][{R6,R7}];
#def_label(sync)
    BSYNC B0;
#def_label(join)
    MOV R12, 1;
    MOV R14, 0;
#def_label(loop)
    IADD3 R10, PT, PT, R10, R12, RZ;
    S2R R12, SR_TID.X;
    IADD3 R14, PT, PT, R14, 1, RZ;
    ISETP.LT.U32.AND P1, PT, R14, 3, PT;
    @P1 BRA #label(loop);
    SHF.L.U32 R30, R8, 0x2, RZ;
    LDGSTS.E.32 [R30],desc[{UR4,UR5}][{R6,R7}];
    BSSY B1, #label(after_commit);
    @P0 BRA #label(commit_other);
    LDGDEPBAR;
    BRA #label(commit_sync);
#def_label(commit_other)
    LDGDEPBAR;
#def_label(commit_sync)
    BSYNC B1;
#def_label(after_commit)
    LDGSTS.E.32 [R30+0x100],desc[{UR4,UR5}][{R6,R7}+0x200];
    LDGDEPBAR;
    DEPBAR.LE SB0, 1;
    LDS R13, [R30];
    DEPBAR.LE SB0, 0;
    LDS R15, [R30+0x100];
    IADD3 R10, PT, PT, R10, R13, R15;
    STG.E desc[{UR4,UR5}][{R6,R7}+0x100], R10;
    EXIT;
}'''


def test_gpu():
    verify_sass(schedule_sass(GPU_SOURCE))
    result = assemble_kernel(GPU_SOURCE, auto_schedule=True, strict_deps=True)
    run_gpu_words(result.encoded)

    # The divergent first stage and converged second stage share a copy counter.
    f = import_sass(GPU_SOURCE)
    claims = tuple((i.id, 'wr_sb') for i in f.instructions if i.mnemonic == 'LDGDEPBAR')
    waits = tuple(i.id for i in f.instructions if i.opcode == 'DEPBAR.LE')
    stream = ScoreboardStream('copies', claims, waits)
    g = replace(f, scoreboard_streams=(stream,)).schedule()
    g.verify_schedule()
    assert len(claims) == 3 and len(waits) == 2
    sb = g.instructions[waits[0]].slots['sbidx']
    assert all(sb not in inst.controls['req_bits'] for inst in g.instructions)
    assert all(g.instructions[pc].controls[field] == g.instructions[waits[0]].slots['sbidx'] for pc, field in claims)
    run_gpu_words(g.encode())


def run_gpu_words(encoded):
    from probe_fixed_raw_mio_return import native_template
    from sassdbg.cubin import _sections

    ptxas = os.environ.get('PTXAS', '/usr/local/cuda-13.4/bin/ptxas')
    with tempfile.TemporaryDirectory() as tmp:
        image = bytearray(native_template(Path(tmp), ptxas, live_regs=32))
    section = next(s for s in _sections(image) if s.name == '.text.rfprobe')
    exit_pc, = [pc for pc in range(section.off, section.off + section.size, 16)
                if struct.unpack_from('<H', image, pc)[0] == 0x794d]
    prefix = encoded[:-1]
    padding = (exit_pc - section.off) // 16 - len(prefix)
    assert padding >= 0
    words = prefix + assemble_flat('NOP;[7:7:{}:1:0]') * padding + encoded[-1:]
    image[section.off:exit_pc + 16] = b''.join(struct.pack('<QQ', *w) for w in words)
    mod = CudaModule(bytes(image))
    ptr = mod.devmem_alloc(768)
    try:
        for launch in range(8):
            xs = [launch * 1000 + 7 * i for i in range(64)]
            ys = [x ^ 0x5a5a for x in xs]
            mod.device_write(ptr, struct.pack('<64I', *xs) + bytes(256) + struct.pack('<64I', *ys))
            mod.launch('rfprobe', grid=(1,), block=(64,), args=[ptr, 0], shared_mem=512)
            mod.synchronize()
            actual = struct.unpack('<64I', mod.device_read(ptr + 256, 256))
            expected = tuple((x if i < 16 else 99) + 1 + 2*i + x + ys[i] for i, x in enumerate(xs))
            assert actual == expected, (launch, actual)
    finally:
        mod.devmem_free(ptr)


if __name__ == '__main__':
    test_tuple_backedge_gaps()
    test_late_read_overwrites()
    test_calls()
    test_flow()
    test_variant_horizon()
    test_uniform_branch_does_not_narrow_lane_predicate()
    test_unrolled_paths()
    test_gpu()
    print('cfg_schedule: path diagnostics and 16 two-warp divergent/loop launches passed')
