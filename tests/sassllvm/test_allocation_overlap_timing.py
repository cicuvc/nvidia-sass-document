"""Single-warp RF overlap probes. Run on an idle sm_120.

SASSLLVM_TIMING=1 opts into the small fixed controls. Combine with
SASSLLVM_STRESS=1 to check a larger, deterministic set of physical layouts.
"""

import itertools
import os
import random
import statistics
import unittest

from assembler import assemble, import_sass
from sassllvm.allocation_overlap import evaluate_read_overlap
from sassllvm.pipeline import compile_kernel
from test_allocation_bank_timing import collector_stream, sample


_HEAD = """#fn rfprobe(output<8>, a<4>, b<4>, c<4>) {
    LDCU.64 {UR0,UR1},#spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
    LDC.64 {R8,R9},#param(output);[1:7:{}:1:0]
    LDC R0,#param(a);[2:7:{}:1:0]
    LDC R1,#param(b);[2:7:{}:1:0]
    LDC R3,#param(c);[2:7:{}:1:0]
    MOV32I R4,0x40000000;[7:7:{}:1:0]
    MOV32I R5,0x40000000;[7:7:{}:1:0]
    MOV32I R6,0x40000000;[7:7:{}:1:0]
    MOV32I R7,0x40000000;[7:7:{}:1:0]
    IADD3 RZ,R3,R1,R0;[7:7:{2}:1:0]
    CS2R {R10,R11},SR_CLOCKLO;[7:7:{}:6:0]
"""

_TAIL = """    CS2R {R2,R3},SR_CLOCKLO;[7:7:{}:1:0]
    MOV RZ,R1;[7:7:{}:1:0]
    S2R R0,SR_TID.X;[1:7:{}:2:0]
    IMAD.WIDE.U32 {R0,R1},R0,8,{R8,R9};[7:7:{1}:8:1]
    STG.E.64 desc[{UR0,UR1}][{R0,R1}],{R10,R11};[7:7:{0}:1:0]
    STG.E.64 desc[{UR0,UR1}][{R0,R1}+0x100],{R2,R3};[7:7:{}:1:0]
    EXIT;[7:7:{}:1:0]
}
"""


def build(pattern, *, discard=True, length=192):
    body = []
    for i in range(length):
        words = pattern[i % len(pattern)]
        op = "FFMA" if len(words) == 3 else "FADD" if words.isupper() else "FMUL"
        dest = "RZ" if discard else f"R{12 + i % 16}"
        # Rotate source numbers while preserving the parity and role of
        # every operand. No two inputs of a single operation can alias.
        offset = i // 3 % 3
        choices = {"E": (0, 4, 6), "O": (3, 5, 7)}
        it = {b: iter(regs[offset:] + regs[:offset]) for b, regs in choices.items()}
        sources = ",".join(f"R{next(it[b])}" for b in words.upper())
        body.append(f"    {op} {dest},{sources};[7:7:{{}}:1:0]\n")
    source = _HEAD + "".join(body) + _TAIL
    m = import_sass(source)
    first, last = [i for i, op in enumerate(m.instructions) if op.mnemonic == "CS2R"]
    report = evaluate_read_overlap(m, start=first + 1, stop=last)
    return assemble(source, strict_deps=True), report


def layouts():
    rng = random.Random(61786)
    ffma = ["".join(s) for s in itertools.product("EO", repeat=3)]
    fadd = ["EE", "EO", "OE", "OO"]
    fmul = [s.lower() for s in fadd]
    for choices in (ffma, fadd, fmul, ffma + fadd + fmul):
        for _ in range(128):
            size = rng.choice((4, 6, 8, 12, 16, 24))
            yield tuple(rng.choices(choices, k=size))


@unittest.skipUnless(os.environ.get("SASSLLVM_TIMING") == "1", "requires idle sm_120")
class OverlapTiming(unittest.TestCase):
    def test_single_pin(self):
        # With reuse disabled the same two cold rows are required at
        # every PC. Moving C changes the parity of half of the Ra reads.
        for n in (16, 32, 64, 192):
            kernel, pins = collector_stream(n)
            predicted, observed = [], []
            for reg in (2, 3):
                image = compile_kernel(kernel, pins=pins | {"c": reg},
                                       bank_aware=False, reuse=False)
                pcs = [pc for pc, site in enumerate(image.ids) if site == "body"]
                # The first FFMA can carry a setup stall. Skip it in both.
                report = evaluate_read_overlap(image.machine, start=pcs[1], stop=pcs[-1] + 1)
                self.assertEqual(report.serial_cycles, 2 * (n - 1))
                predicted.append(report.cycles)
                observed.append(sample(image.cubin))
            print(f"FFMA x{n} clocks={observed} interior estimate={predicted}")
            self.assertLess(observed[1], observed[0])
            self.assertAlmostEqual(observed[0] - observed[1], predicted[0] - predicted[1],
                                   delta=4)

    def test_dense_controls(self):
        for pattern in (("EEO",), ("EEO", "EOO"), ("EEO",) * 4 + ("EOO",) * 4,
                        ("EEO", "EOE", "OEE", "EEO", "OOE", "OEO", "EOO", "OOE"),
                        ("EO", "EO", "EE", "OO"), ("EO", "EO", "EO", "EE", "OO"),
                        ("ee", "oo")):
            with self.subTest(pattern=pattern):
                cubin, report = build(pattern)
                actual = sample(cubin) / len(report.instructions)
                print(f"{pattern} observed={actual:.4f} model={report.cycles_per_op:.4f}")
                self.assertAlmostEqual(actual, report.cycles_per_op, delta=0.08)

    @unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "long timing probe")
    def test_repeated_layouts(self):
        errors, serial, floor = [], [], []
        for pattern in layouts():
            for discard in (True, False):
                cubin, report = build(pattern, discard=discard)
                ticks = sample(cubin)
                n = len(report.instructions)
                errors.append(abs(ticks - report.cycles) / n)
                serial.append(abs(ticks - report.serial_cycles) / n)
                floor.append(abs(ticks - report.floor) / n)
        print(f"{len(errors)} samples, mean absolute errors in clocks/op. "
              f"overlap={statistics.mean(errors):.5f}, serial={statistics.mean(serial):.5f}, "
              f"floor={statistics.mean(floor):.5f}, worst overlap={max(errors):.5f}, "
              f"overlap within 0.04={sum(e <= 0.04 for e in errors)}")
        self.assertLess(statistics.mean(errors), statistics.mean(floor))
        self.assertLess(statistics.mean(errors), statistics.mean(serial))
