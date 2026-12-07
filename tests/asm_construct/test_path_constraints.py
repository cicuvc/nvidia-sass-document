"""Differential checks of learned clauses against exhaustive encoded controls."""
from dataclasses import replace
from itertools import product
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import import_sass, schedule_sass, verify_sass
from assembler.catalog_v2 import sm120_backend
from assembler.cfg_schedule import verify_controls
from assembler.operand import Sched
from assembler.path_constraints import PathClauses
from assembler.pinned_schedule import schedule_pinned
from assembler.sass_cfg import machine_control_flow
from assembler.sass_dependencies import machine_operation
from assembler.sass_latencies import model_for
from assembler.sass_schedule import _encoded_controls


def exhaustive(source, producer, carrier, endpoints):
    function = import_sass(source)
    matcher, encoder = sm120_backend()
    model = model_for(matcher.db)
    matches = list(function._matches())
    ops = [machine_operation(inst, match, model) for inst, match in zip(function.instructions, matches)]
    cfg = machine_control_flow(function, 'require')
    masks = [set(), {0}, {1, 2}]
    counts = [0, 0]
    for stall, *locked in product((1, 2), masks, masks):
        pins = [dict(wr_sb=7, rd_sb=7, stall=8, yield_val=0, req_bits=set()) for _ in ops]
        del pins[producer]['wr_sb'], pins[carrier]['req_bits']
        pins[producer]['stall'] = stall
        for i, mask in zip(endpoints, locked, strict=True):
            pins[i]['req_bits'] = mask
        candidate = [Sched(**pin) for pin in pins]
        # These are the only two free fields, with 7 * 64 possible assignments.
        for board, mask in product((*range(6), 7), range(64)):
            candidate[producer].wr_sb = board
            candidate[carrier].req_bits = {b for b in range(6) if mask >> b & 1}
            try:
                verify_controls(ops, cfg, candidate, model)
                _encoded_controls(encoder, matches, candidate)
            except ValueError:
                continue
            break
        else:
            candidate = None
        try:
            out = schedule_pinned(ops, cfg, pins, model)
        except ValueError:
            assert candidate is None, (stall, locked, candidate)
            counts[0] += 1
        else:
            verify_controls(ops, cfg, _encoded_controls(encoder, matches, out), model)
            assert candidate is not None, (stall, locked, out)
            assert all(all(getattr(c, k) == v for k, v in pin.items()) for c, pin in zip(out, pins))
            counts[1] += 1
    assert all(counts), counts
    return counts


def test_conditional_carrier():
    # The wait at the MUFU reads R8 but initially reclaims the LDC board.
    # Fixing the later empty mask requires changing the MUFU claim itself.
    src = ('LDC R8,c[0][0];[3:7:{}:2:0] MUFU.RCP R2,R8;[?:7:{3}:2:0] '
           'MOV R4,R8;[7:7:{}:2:0] MOV R5,R2;[7:7:{2,3}:5:0]')
    fn = import_sass(src)
    seed = [Sched(**inst.pins) for inst in fn.instructions]
    seed[1].wr_sb = 3
    with patch('assembler.sass_schedule._automatic_controls', return_value=seed), \
         patch('assembler.pinned_schedule._batch_claims', side_effect=ValueError):
        out = fn.schedule()
    assert out.instructions[1].controls['wr_sb'] == 2
    out.verify_schedule()


def test_component_merge():
    clauses = PathClauses()
    for key in 'abcd':
        clauses.variable(key, (0, 1), 0)
    # Two independent disjunctions. Then forbid every way of satisfying
    # both at once, including the initial choices and their alternatives.
    positive = [(('a', 2), ('b', 2)), (('c', 2), ('d', 2))]
    exclusions = [((x, 1), (y, 1)) for x, y in product('ab', 'cd')]
    for _ in range(5):
        violated = [c for c in positive + exclusions
                    if not any(clauses.values[k] & mask for k, mask in c)]
        assert violated
        for c in violated:
            clauses.add(c, str(c))
        try:
            clauses.solve()
        except ValueError:
            assert set(clauses.clauses) == set(positive + exclusions)
            return
    raise AssertionError('unsatisfiable merged component accepted')


def test_required_waits():
    source = 'LDG.E R8,[{R2,R3}];[4:7:{}:?:?] MOV R9,R8;[?:?:{2,?}:?:?]'
    # Keep the lower bound through text import, re-emission and independent verification.
    out = schedule_sass(source)
    verify_sass(out)
    fn = import_sass(source)
    assert fn.instructions[1].required_waits == {2} and 'required_waits=[sb2]' in fn.to_mir()
    result = fn.schedule()
    assert result.instructions[1].controls['req_bits'] == {2, 4}
    result.verify_schedule()
    consumer = result.instructions[1]
    tampered = replace(consumer, controls=dict(consumer.controls, req_bits={4}))
    try:
        replace(result, instructions=(result.instructions[0], tampered)).verify_schedule()
    except ValueError:
        pass
    else:
        raise AssertionError('missing caller-required wait accepted')
    # Exercise the exact fallback even when a faster allocation is possible.
    with patch('assembler.sass_schedule._automatic_controls', side_effect=ValueError), \
         patch('assembler.pinned_schedule._batch_claims', side_effect=ValueError):
        verify_sass(schedule_sass(source))
    for inst, expected_yield in [('NOP', 1), ('FFMA R0,R1,R2,R3', 0)]:
        result = import_sass(inst + ';[?:?:?:?:?:1]').schedule()
        assert result.instructions[0].controls['yield_val'] == expected_yield
        result.verify_schedule()


if __name__ == '__main__':
    test_required_waits()
    test_conditional_carrier()
    test_component_merge()
    diamond = ('LDG.E R8,[{R2,R3}]; @P0 BRA #label(arm); NOP; MOV R9,R8; EXIT; '
               '#def_label(arm) MOV R10,R8; EXIT;')
    loop = ('#def_label(top) MOV R10,R8; LDC R8,c[0x0][0x380]; NOP; '
            '@P0 BRA #label(top); MOV R9,R8; EXIT;')
    print('diamond and loop (infeasible, feasible):',
          exhaustive(diamond, 0, 2, (3, 5)), exhaustive(loop, 1, 2, (0, 4)))
