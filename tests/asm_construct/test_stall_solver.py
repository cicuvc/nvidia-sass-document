"""CPU regressions for the stall solver, latency lifter and connector graph."""
import itertools
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import _make_matcher_encoder
from assembler.sass_dependencies import bind_instruction, dependency_graph
from assembler.sass_latencies import sm120_model
from assembler.sass_parser import Lexer, Parser
from assembler.stall_solver import Gap, solve_stalls
from tools.lift_latencies import lift, render


def test_intervals():
    assert solve_stalls([], []) == []
    assert solve_stalls([1, 1, 1], [Gap(0, 2, 28)]) == [13, 15, 1]
    assert solve_stalls([1, 0, 1], [Gap(0, 2, 5)], ceilings=[15, 0, 15]) == [5, 0, 1]
    # Exhaust all encodings for each of 540 overlapping-constraint problems,
    # including floors > 1, right-endpoint ties, and infeasible upper bounds.
    minima = [1, 2, 1, 1]
    schedules = list(itertools.product(*(range(m, 4) for m in minima)))
    for gaps in itertools.product(range(1, 6), range(2, 8), range(1, 7), range(1, 4)):
        edges = [Gap(i, j, n) for (i, j), n in zip(((1, 2), (0, 2), (1, 3), (2, 3)), gaps)]
        feasible = [s for s in schedules if all(sum(s[e.before:e.after]) >= e.cycles for e in edges)]
        if feasible:
            actual = solve_stalls(minima, edges, maximum=3)
            assert tuple(actual) in feasible and sum(actual) == min(map(sum, feasible))
        else:
            try:
                solve_stalls(minima, edges, maximum=3)
            except ValueError as exc:
                assert 'encodable' in str(exc)
            else:
                raise AssertionError(gaps)


def test_config_and_graph():
    config = lift((ROOT / 'sm120_latencies.txt').read_text())
    private = ROOT / 'assembler/latencies/sm120.dependencies.json'
    assert render(config) == private.read_text()
    assert len(config['tables']) == 17
    model = sm120_model()
    m, _ = _make_matcher_encoder()

    def edges(src):
        insts = Parser(Lexer(src).tokenize(), unscheduled=True).parse()
        ops = [bind_instruction(i, m.match(i), m.db, model) for i in insts]
        return [(e.reason, e.cycles) for e in dependency_graph(ops, model)]

    for src, reason, cycles in [
        ('MOV R1,0; MOV R1,2;', 'OUTPUT(GPR[1]) MOV.Rd -> MOV.Rd', 2),
        ('FFMA R1,R2,R3,R4; LDS R2,[R9];', 'ANTI(GPR[2]) FFMA.Ra -> LDS.Rd', 2),
        ('UIADD3 UR1,UPT,UPT,UR2,UR3,UR4; UMOV UR1,0;', 'OUTPUT(UGPR[1]) UIADD3.URd -> UMOV.URd', 7),
        ('UIADD3 UR1,UPT,UPT,UR2,UR3,UR4; UMOV UR2,0;', 'ANTI(UGPR[2]) UIADD3.URa -> UMOV.URd', 3),
        ('SEL R0,R2,R3,P1; ISETP.EQ.AND P1,PT,R4,R5,PT;', 'ANTI(PRED[1]) SEL.Pp -> ISETP.Pu', 1),
        ('USEL UR0,UR2,UR3,UP1; UISETP.EQ.AND UP1,UPT,UR4,UR5,UPT;',
         'ANTI(UPRED[1]) USEL.UPp -> UISETP.UPu', 1),
        ('UISETP.EQ.AND UP0,UPT,UR1,UR2,UPT; USETMAXREG.TRY_ALLOC.CTAPOOL UP0,32;',
         'OUTPUT(UPRED[0]) UISETP.UPu -> USETMAXREG.UPu', 8),
        ('STG.E [{R2,R3}],R8; MOV R8,1;', 'ANTI(GPR[8]) STG.Rb -> MOV.Rd', 0),
        ('BAR.SYNC 0; LDS R1,[R2];', 'PIPE(mio) BAR -> LDS', 6),
        ('CGAERRBAR; CCTL.IVALL;', 'PIPE(mio) CGAERRBAR -> CCTL', 6),
        ('DEPBAR.LE SB0,0; NOP;', 'PIPE(mio) DEPBAR -> NOP', 4),
        ('MOV.64 {R2,R3},{R4,R5}; FFMA R9,R10,R11,R12;', 'PIPE(fixed) MOV -> FFMA', 2),
        ('BAR.SYNC.DEFER_BLOCKING 0; UIADD3 UR1,UR2,URZ,URZ; UTMASTG.1D [UR8],[UR16];',
         'PIPE(mio) BAR -> UTMASTG', 6),
    ]:
        assert (reason, cycles) in edges(src), src
    assert not any(reason.startswith('PIPE(') for reason, _ in
                   edges('BAR.SYNC.DEFER_BLOCKING 0; LOP3.LUT R1,R2,R3,R4,0x96,!PT;'))

    # A missing cell stays distinguishable from ORDERED_ZERO, HARD(1) and '-'.
    args = ('NOP', 'Ctl', frozenset())
    assert model.gap('OUTPUT', 'CONTROL', args, args) == 1
    assert model.gap('OUTPUT', 'SCOREBOARD', args, args) is None
    assert model.gap('TRUE', 'RPC', args, args) is None
    assert 'MOVM' in model.groups['MIO_SLOW_OPS']
    assert model.selectors('CSMTEST', 'PR_PRED', frozenset({'VTG_PRED'}))
    assert not model.selectors('CSMTEST', 'PR_PRED', frozenset())


if __name__ == '__main__':
    test_intervals()
    test_config_and_graph()
    print('stall_solver: exhaustive small schedules, latency config and connector graphs passed')
