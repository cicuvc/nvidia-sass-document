"""Opt-in GB202 destination-parity experiment with fixed source assignments.

SASSLLVM_TIMING=1 python3 -m unittest discover -s tests/sassllvm -p '*writeback.py'
"""

from dataclasses import replace
import os
import statistics
import struct
import unittest
from itertools import product

from assembler import CudaModule
from sassllvm.allocation import AllocationError
from sassllvm.allocation_banks import evaluate_banks
from sassllvm.allocation_writeback import evaluate_writeback
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel


_FORMS = {
    "FADD": ("FADD $0,$1,$2", ("a", "b")),
    "FMUL": ("FMUL $0,$1,$2", ("a", "b")),
    "FFMA": ("FFMA $0,$1,$2,$3", ("a", "b", "c")),
    "HADD2": ("HADD2 $0,$1,$2", ("a", "b")),
    "IADD": ("IADD $0,PT,$1,$2", ("a", "b")),
    "IADD3": ("IADD3 $0,$1,$2,$3", ("a", "b", "c")),
    "LOP3": ("LOP3.LUT $0,$1,$2,RZ,0x3c,!PT", ("a", "b")),
    "MOV": ("MOV $0,$1", ("a",)),
    "MOV32I": ("MOV32I $0,0x123", ()),
    "disabled": ("@!PT FFMA $0,$1,$2,$3", ("a", "b", "c")),
}


def build(ops, count, parity, *, load=None, reuse=True, warm=True, linear=False):
    """Rotate destinations to keep writes to one word at least 24 issues apart."""
    regs = {"out": Reg("R", 2), "data": Reg("R", 2), "desc": Reg("UR", 2),
            "tid": Reg(), "addr": Reg("R", 2), "t0": Reg("R", 2), "t1": Reg("R", 2),
            "a": Reg(), "b": Reg(), "c": Reg(), "hot": Reg(), "check": Reg()}
    pins = dict(out=2, data=6, desc=4, tid=8, addr=10, t0=20, t1=22,
                a=24, b=27, c=28, hot=30, check=32)
    body = [
        Inst("desc", "LDCU.64 $0,#spec_const(SLOT_DEFAULT_CDESC)", ("desc",)),
        Inst("out", "LDC.64 $0,#param(out)", ("out",)),
        Inst("data", "LDC.64 $0,#param(data)", ("data",)),
        Inst("tid", "S2R $0,SR_TID.X", ("tid",)),
        Inst("addr", "IMAD.WIDE.U32 $0,$1,0x20,$2", ("addr",), ("tid", "out")),
        Inst("a", "MOV32I $0,0x3f800000", ("a",)),
        Inst("b", "MOV32I $0,0x40000000", ("b",)),
        Inst("c", "MOV32I $0,0x3f000000", ("c",)),
    ]
    pointer = "data"
    if linear:
        pointer = "inp"
        regs[pointer], pins[pointer] = Reg("R", 2), 16
        body.append(Inst("inptr", "IMAD.WIDE.U32 $0,$1,0x4,$2", (pointer,), ("tid", "data")))
    if warm:
        body.extend([Inst("hot", "LDG.E $0,desc[$1][$2]", ("hot",), ("desc", pointer), "load"),
                     Inst("warm", "IADD3 RZ,$0,RZ,RZ", (), ("hot",))])
    elif load is None:
        raise ValueError("cold control requires a timed load")
    else:
        # Let the MOV32I inputs settle before the timer. Otherwise
        # scheduling can add three stalls to the timed LDG.
        body.extend(Inst(f"settle{i}", "NOP") for i in range(3))
    body.append(Inst("start", "CS2R $0,SR_CLOCKLO", ("t0",)))
    check = "hot"
    if load is not None:
        check = "loaded"
        regs[check], pins[check] = Reg(), 40 + load
        body.append(Inst("ldg", "LDG.E $0,desc[$1][$2]", (check,), ("desc", pointer), "load"))
    period = max(24, len(parity))
    for i in range(count):
        op, dest = ops[i % len(ops)], f"out{i % period}"
        regs[dest] = Reg()
        pins[dest] = 50 + 2 * (i % period) + int(parity[i % len(parity)])
        if op == "NOP":
            body.append(Inst(f"op{i}", "NOP"))
        else:
            text, inputs = _FORMS[op]
            body.append(Inst(f"op{i}", text, (dest,), inputs))
    body.extend([
        Inst("check", "IADD3 $0,$1,RZ,RZ", ("check",), (check,)),
        Inst("stop", "CS2R $0,SR_CLOCKLO", ("t1",)),
        Inst("st0", "STG.E.64 desc[$0][$1],$2", (), ("desc", "addr", "t0"), "store"),
        Inst("st1", "STG.E.64 desc[$0][$1+0x8],$2", (), ("desc", "addr", "t1"), "store"),
        Inst("st2", "STG.E desc[$0][$1+0x10],$2", (), ("desc", "addr", "check"), "store"),
        Inst("exit", "EXIT", effect="branch"),
    ])
    kernel = Kernel("rfwb", (("out", 8), ("data", 8)), regs, (Block("entry", tuple(body)),))
    return compile_kernel(kernel, pins=pins, reuse=reuse, bank_aware=False)


def sample(image):
    mod = CudaModule(image.cubin)
    out, data = mod.devmem_alloc(32 * 32), mod.devmem_alloc(128)
    try:
        linear = "inp" in image.allocation.kernel.regs
        words = [0x12345678 + n for n in range(32)]
        mod.device_write(data, struct.pack("<32I", *words))
        samples = []
        for rep in range(17):
            mod.launch("rfwb", grid=(1,), block=(32,), args=[out, data])
            mod.synchronize()
            record = mod.device_read(out, 32 * 32)
            elapsed = []
            for lane, (t0, t1, check) in enumerate(struct.iter_unpack("<QQI12x", record)):
                if check != words[lane if linear else 0]:
                    raise AssertionError(f"unexpected LDG value {check:#x}")
                elapsed.append(t1 - t0)
            if rep:
                samples.append(statistics.median(elapsed))
        return statistics.median(samples)
    finally:
        mod.devmem_free(data)
        mod.devmem_free(out)


def free_one(image, name, **options):
    pins = {v: base for v, base in image.allocation.bindings.items() if v != name}
    return compile_kernel(image.allocation.kernel, pins=pins, **options)


class WritebackSelection(unittest.TestCase):
    def test_measured_window_and_negative_controls(self):
        image = build(("FFMA",), 40, "0", load=0)
        self.assertIsNone(image.allocation.writeback)
        report = evaluate_writeback(image.machine)
        self.assertIn("hot", report.assumption)
        self.assertEqual((report.conflicts, report.peak), (1, 5))
        w, = report.windows
        self.assertEqual((w.load_pc, w.consumer_pc), (image.ids.index("ldg"), image.ids.index("check")))
        self.assertEqual((w.bank, w.load_register), (0, 40))
        self.assertEqual([image.ids[pc] for pc, _ in w.writers], [f"op{i}" for i in range(27, 32)])
        for op, n, reuse in (("FFMA", 40, False), ("FFMA", 24, True), ("HADD2", 40, False),
                             ("IADD3", 40, True), ("LOP3", 40, False), ("disabled", 40, True)):
            with self.subTest(op=op, length=n):
                control = build((op,), n, "0", load=0, reuse=reuse)
                self.assertFalse(evaluate_writeback(control.machine).windows)

    def test_both_load_parities_and_scalar_pipelines(self):
        for parity, ops in ((0, ("FADD",)), (1, ("IADD",)), (1, ("MOV32I",)),
                            (0, ("FADD", "MOV", "FMUL", "IADD"))):
            for change in (False, True):
                pattern = "".join(str(parity ^ (change and n == 28)) for n in range(40))
                image = build(ops, 40, pattern, load=parity, reuse=False)
                report = evaluate_writeback(image.machine)
                self.assertEqual((report.peak, report.conflicts), (4, 0) if change else (5, 1))

    def test_tie_break_keeps_controls_reuse_and_read_banks(self):
        image = build(("FFMA",), 40, "0", load=0)
        for mode, name in product(("default", "tuned"), ("loaded", "out3")):
            options = dict(schedule_mode=mode, required_reuse={("op27", 0): ("Ra", "Rb", "Rc")})
            before = free_one(image, name, **options)
            after = free_one(image, name, writeback_aware=True, **options)
            a = after.allocation
            self.assertEqual(a.initial_writeback, evaluate_writeback(before.machine))
            self.assertEqual(a.writeback, evaluate_writeback(after.machine, banks=a.banks))
            self.assertEqual((a.initial_writeback.conflicts, a.writeback.conflicts), (1, 0))
            self.assertEqual(a.bindings[name], 1)
            self.assertEqual(a.usage, before.allocation.usage)
            self.assertEqual(after.ids, before.ids)
            self.assertEqual(a.banks, evaluate_banks(after.machine))
            for x, y in zip(before.machine.instructions, after.machine.instructions, strict=True):
                self.assertEqual(x.controls, y.controls)
            for x, y in zip(before.allocation.banks.instructions, a.banks.instructions, strict=True):
                self.assertEqual((x.cycles, x.hot_cycles), (y.cycles, y.hot_cycles))

    def test_all_pinned_and_reserved(self):
        image = build(("FFMA",), 40, "0", load=0)
        fixed = free_one(image, None, writeback_aware=True, bank_aware=False)
        self.assertEqual(fixed.cubin, image.cubin)
        self.assertEqual(fixed.allocation.writeback.conflicts, 1)
        self.assertIsNone(fixed.allocation.banks)
        reserved = free_one(image, "loaded", writeback_aware=True, reserved={"R": (1,)})
        self.assertNotEqual(reserved.allocation.bindings["loaded"], 1)
        with self.assertRaisesRegex(AllocationError, "writeback_aware"):
            free_one(image, None, writeback_aware=1)

    def test_cannot_trade_a_read_conflict_for_a_write(self):
        image = build(("FFMA",), 40, "0", load=0)
        k = image.allocation.kernel
        # Source b is pinned odd. Moving the load to an odd register
        # would raise cold collection cost at its first consumer.
        ops = tuple(replace(i, text="IADD3 $0,$1,$2,RZ", uses=("loaded", "b"))
                    if i.id == "check" else i for i in k.instructions)
        k = replace(k, blocks=(Block("entry", ops),))
        pins = {v: base for v, base in image.allocation.bindings.items() if v != "loaded"}
        before = compile_kernel(k, pins=pins)
        after = compile_kernel(k, pins=pins, writeback_aware=True)
        self.assertEqual(after.cubin, before.cubin)
        self.assertEqual(after.allocation.writeback.conflicts, 1)


@unittest.skipUnless(os.environ.get("SASSLLVM_TIMING") == "1", "requires an idle sm_120")
class WritebackTiming(unittest.TestCase):
    def measure(self, ops, lengths, patterns, *, load=None, reuse=True):
        times = {p: [] for p in patterns}
        for n in lengths:
            reference = None
            for pattern in patterns:
                image = build(ops, n, pattern, load=load, reuse=reuse)
                signature = [(i.opcode, i.data_reads, i.complete_controls())
                             for i in image.machine.instructions]
                if reference is not None:
                    self.assertEqual(signature, reference)
                reference = signature
                times[pattern].append(sample(image))
        return times

    def test_math(self):
        lengths = (96, 192, 384, 768)
        for ops in (("FFMA", "FFMA"), ("HADD2", "FFMA"), ("IADD3", "HADD2", "FFMA")):
            patterns = ["".join(p) for p in product("01", repeat=len(ops))]
            for p, values in self.measure(ops, lengths, patterns).items():
                slope, _ = statistics.linear_regression(lengths, values)
                print(f"{ops} parity={p} clocks={values} cycles/op={slope:.4f}")

    def test_load_completion(self):
        lengths = (24, 32, 40, 48, 56, 64)
        for load in (0, 1):
            for reuse in (False, True):
                for p, values in self.measure(("FFMA",), lengths, ("0", "1", "01"),
                                              load=load, reuse=reuse).items():
                    print(f"load={load} FFMA parity={p} reuse={reuse} clocks={values}")

    def test_one_opposite_destination(self):
        # Keep every destination distinct. A single opposite-bank write
        # helps separate a late load completion from ordinary ALU conflicts.
        positions = (-1, 26, 27, 31, 39)
        for load in (0, 1):
            patterns = ["".join(str(load ^ (i == pos)) for i in range(40)) for pos in positions]
            times = self.measure(("FFMA",), (40,), patterns, load=load)
            print(f"load={load} one opposite FFMA at {positions} "
                  f"clocks={[times[p][0] for p in patterns]}")

    def test_allocator_moves_one_word(self):
        for ops in (("FFMA",), ("FADD",), ("IADD",), ("MOV32I",), ("FADD", "MOV", "FMUL", "IADD")):
            for warm, linear in product((False, True), repeat=2):
                reuse = ops == ("FFMA",)
                image = build(ops, 40, "0", load=0, reuse=reuse, warm=warm, linear=linear)
                for movable in ("loaded", "out3"):
                    before = free_one(image, movable, reuse=reuse)
                    after = free_one(image, movable, reuse=reuse, writeback_aware=True)
                    self.assertEqual(after.allocation.initial_writeback, evaluate_writeback(before.machine))
                    self.assertEqual(after.allocation.initial_writeback.conflicts, 1)
                    self.assertEqual(after.allocation.writeback.conflicts, 0)
                    print(f"{ops} warm={warm} linear={linear} move={movable} "
                          f"before={sample(before)} after={sample(after)}")
