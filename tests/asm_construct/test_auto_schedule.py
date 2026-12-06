"""sm_120 automatic controls, including physical hazards and six-SB pressure."""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble, assemble_kernel, assemble_flat, parse_sass, schedule_sass


def controls(text):
    encoded = assemble_flat(text, auto_schedule=True)
    explicit = schedule_sass(text)
    assert encoded == assemble_flat(explicit)
    result = [inst.sched for inst in parse_sass(explicit)]
    assert all(s.yield_val == int(s.stall >= 3) for s in result)
    return result


# Use independent source/destination registers so only the intended RAW binds.
profile = Path(__file__).resolve().parents[2] / 'assembler/latencies/sm120.raw-gap-rules.json'
for producer, consumer, default, experimental in [
    ('IADD3 R1,PT,PT,R8,R9,R10', 'IADD3 R2,PT,PT,R5,R1,R6', 6, 4),
    ('IADD3 R1,PT,PT,R8,R9,R10', 'FFMA R2,R1,R5,R6', 6, 6),
    ('FFMA R1,R8,R9,R10', 'IADD3 R2,PT,PT,R1,R5,R6', 5, 5),
    ('FFMA R1,R8,R9,R10', 'FFMA R2,R1,R5,R6', 4, 4),
    ('MOV R1,1', 'STS [RZ],R1', 8, 8),
]:
    source = f'{producer}; {consumer};'
    for selected, expected in [(profile, experimental), (None, default)]:
        assert parse_sass(schedule_sass(source, latency_profile=selected))[0].sched.stall == expected

# Includes register 63, often confused with URZ on earlier architectures.
a, b, c = controls('FFMA R63,R4,R5,R6; NOP; FFMA R8,R63,R5,R6;')
assert (a.stall, b.stall) == (1, 3)
assert all((s.wr_sb, s.rd_sb) == (7, 7) for s in [a, b, c])

p, q = controls('MOV R63, 1; STS [RZ], R63;')
assert p.stall == 8  # MIO_SLOW_OPS includes multiline set algebra
a, b, c = controls('LDG.E R4,[{R0,R1}]; STG.E [{R2,R3}],R4; MOV R4,1;')
assert a.wr_sb in b.req_bits and b.rd_sb in c.req_bits
a, b = controls('LDG.E R4,[{R0,R1}]; MOV R4,1;')
assert a.wr_sb in b.req_bits  # variable writer -> fixed writer

ld = 'LDG.E R{},[{{R0,R1}}];'
use = 'FFMA R40,R{},R50,R51;'
s = controls(' '.join([ld.format(i) for i in range(8, 15)]
                      + [use.format(i) for i in range(8, 15)]))
assert len({i.wr_sb for i in s[:6]}) == 6
assert s[6].req_bits and s[6].wr_sb in s[6].req_bits
# At each use, its claim must have been drained since its producer.
assert all(any(s[j].wr_sb in t.req_bits for t in s[j+1:8+j]) for j in range(7))

stores = controls('STG.E [{R0,R1}],R8; ' * 64 + 'MOV R8,0;')
claims = [ctrl.rd_sb for ctrl in stores[:-1]]
assert len(set(claims)) == 2 and max(claims.count(sb) for sb in set(claims)) == 63
assert stores[-1].req_bits == set(claims)

mma = 'HMMA.16816.F32.BF16 {R16,R17,R18,R19}, {R4,R5,R6,R7}, {R8,R9}, {R12,R13,R14,R15};'
s = controls(mma + ' NOP; MOV R30,R19;')
assert sum(i.stall for i in s[:2]) == 28 and s[0].yield_val and s[1].yield_val
for src in [mma + ' MOV R30,R19;', 'MOV R1,R[UR4];', 'BRA 0x0;']:
    try:
        schedule_sass(src)
    except ValueError:
        pass
    else:
        raise AssertionError(src)

# Operand and guard connectors have distinct RAW columns.
iset = 'ISETP.EQ.AND P0,PT,R1,R2,PT; '
uiset = 'UISETP.EQ.AND UP0,UPT,UR1,UR2,UPT; '
assert controls(iset + 'SEL R3,R1,R2,P0;')[0].stall == 6
assert controls(iset + '@P0 MOV R3,1;')[0].stall == 14
assert controls(uiset + 'USEL UR3,UR1,UR2,UP0;')[0].stall == 4
assert controls(uiset + '@!UP0 UMOV UR3,1;')[0].stall == 11
assert controls(iset + iset)[0].stall == 2
assert controls(iset + 'P2R R3,PR,RZ,0x7f;')[0].stall == 14
assert controls('UR2UP UPR,UR1,0x7f; UP2UR UR2,UPR;')[0].stall == 4
assert controls('UCGABARSET UR1; UCGABARWAIT;')[0].stall == 6
setmax = 'USETMAXREG.TRY_ALLOC.CTAPOOL UP0,32;'
assert controls('MOV R1,0; ' + setmax)[0].stall == 9
assert controls(setmax + setmax)[0].stall == 8
a, b = controls(setmax + ' @UP0 UMOV UR0,3;')
assert a.wr_sb in b.req_bits
controls('RPCMOV.32 Rpc.LO,R1; RPCMOV.32 R4,Rpc.HI;')
try:
    schedule_sass('RPCMOV.32 Rpc.LO,R1; NOP; RPCMOV.32 R4,Rpc.LO;')
except ValueError as exc:
    assert 'no latency rule' in str(exc) and 'RPC[0]' in str(exc)
else:
    raise AssertionError('unknown RPC RAW accepted')

# A guarded overwrite cannot kill a long-latency reaching definition.
s = controls(mma + ' NOP; @P0 MOV R19,1; MOV R2,R19;')
assert sum(i.stall for i in s[:-1]) >= 28
a, b, c = controls('LDG.E R1,[{R2,R3}]; @P0 MOV R1,1; MOV R4,R1;')
assert a.wr_sb in b.req_bits & c.req_bits
a, b = controls('LDG.E R1,desc[{UR4,UR5}][{R8,R9}]; UMOV UR5,0;')
assert a.rd_sb in b.req_bits
a, b = controls('UMOV.64 {UR4,UR5},{UR6,UR7}; UMOV UR2,UR5;')
assert a.stall == 2

# TF32 CUTLASS exercises these mnemonics through the generic scheduler. The
# forms are deliberately not whitelisted: unsupported behavior must surface
# from effects/dependencies rather than from a test-specific eligibility list.
ldsm, reader = controls('LDSM.16.M88.4 {R4,R5,R6,R7}, [R8]; MOV R9,R4;')
assert ldsm.wr_sb in reader.req_bits
a, b = controls('F2FP.TF32.F32.PACK_B R4,R4; FFMA R5,R4,R6,R7;')
assert a.stall == 6
a, b = controls('VOTEU.ANY UP0,P1; @!UP0 UMOV UR4,1;')
assert a.stall == 5
a, b = controls('VOTEU.ANY UR4,UP0,PT; @!UP0 UMOV UR5,1;')
assert (a.stall, a.wr_sb, a.rd_sb) == (5, 7, 7)
assert (b.stall, b.wr_sb, b.rd_sb) == (1, 7, 7)

# MIN_WAIT_NEEDED is a same-base-pipe reissue gap, not a lower bound on the
# producer's own field. Virtual queues within mio_pipe still contend.
bar, consumer = controls('BAR.SYNC 0; LOP3.LUT R1,R2,R3,R4,0x96,!PT;')
assert bar.stall == 1
bar, consumer = controls('BAR.SYNC 0; LDS R1,[R2];')
assert bar.stall == 6
bar, consumer = controls('CGAERRBAR; CCTL.IVALL;')
assert bar.stall == 6
bar, consumer = controls('DEPBAR.LE SB0,0; NOP;')
assert bar.stall == 4

# nvjet HGEMM scheduling mnemonics and caller-owned memory protocols.
assert len(controls('UFSETP.EQU.AND UP0,UPT,UR1,UR2,UPT;')) == 1
assert len(controls('ACQBULK; PREEXIT;')) == 2
syncs = ('@UP0 SYNCS.EXCH.64 URZ,[URZ+0x400],UR10;[5:0:{}:1:0] '
         '@UP0 SYNCS.EXCH.64 URZ,[URZ+0x408],UR10;[5:0:{}:1:0]')
assert len(controls(syncs)) == 2
assert len(controls('UTMACCTL.PF [UR6];[7:0:{}:1:0] '
                    'UTMACCTL.PF [UR8];[7:0:{}:2:0]')) == 2
manual_sleep = ('@!P1 NANOSLEEP.RAND.WARP.SYNCS 0x7530;[7:7:{5}:5:0] '
                'NANOSLEEP.CLEAR P1;[7:7:{}:5:0]')
assert len(parse_sass(schedule_sass(manual_sleep))) == 2

KERNEL = """#fn auto_copy(buf<8>) {
    LDC.64 {R2,R3}, #param(buf);
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);
    S2R R8, SR_TID.X;
    IMAD.WIDE.U32 {R6,R7}, R8, 4, {R2,R3};
    LDG.E R10, desc[{UR4,UR5}][{R6,R7}];
    UMOV UR6, 5;
    UISETP.EQ.AND UP0, UPT, UR6, 5, UPT;
    UMOV UR7, 99;
    @UP0 UMOV UR7, 5;
    MOV R12, UR7;
    ISETP.LT.U32.AND P0, PT, R8, 16, PT;
    @P0 IADD3 R10, PT, PT, R10, R12, RZ;
    STG.E desc[{UR4,UR5}][{R6,R7}+0x100], R10;
    MOV R10, 99;
    STG.E desc[{UR4,UR5}][{R6,R7}+0x200], R10;
    EXIT;
}"""
if __name__ == '__main__':
    result = assemble_kernel(KERNEL, auto_schedule=True, strict_deps=True)
    assert result.code == assemble(KERNEL, auto_schedule=True, strict_deps=True)
    mod = CudaModule(result.code)
    ptr = mod.devmem_alloc(3 * 256)
    try:
        for k in range(8):
            xs = [k * 1000 + 3 * i for i in range(64)]
            mod.device_write(ptr, struct.pack('<64I', *xs) + bytes(512))
            mod.launch(result.kernel_name, grid=(1,), block=(64,), args=[ptr])
            mod.synchronize()
            ys = struct.unpack('<192I', mod.device_read(ptr, 768))
            assert list(ys) == xs + [x + 5 if i < 16 else x for i, x in enumerate(xs)] + [99] * 64
    finally:
        mod.devmem_free(ptr)
    print('auto_schedule: static controls and 8 two-warp launches passed')
