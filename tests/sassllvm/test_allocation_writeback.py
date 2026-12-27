"""Opt-in GB202 destination-parity experiment with fixed source assignments.

SASSLLVM_TIMING=1 python3 -m unittest discover -s tests/sassllvm -p '*writeback.py'
"""

import os
import statistics
import struct
import unittest
from itertools import product

from assembler import CudaModule
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel


def build(ops, count, parity, *, load=None, reuse=True):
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
        Inst("hot", "LDG.E $0,desc[$1][$2]", ("hot",), ("desc", "data"), "load"),
        Inst("warm", "IADD3 RZ,$0,RZ,RZ", (), ("hot",)),
        Inst("start", "CS2R $0,SR_CLOCKLO", ("t0",)),
    ]
    check = "hot"
    if load is not None:
        check = "loaded"
        regs[check], pins[check] = Reg(), 40 + load
        body.append(Inst("ldg", "LDG.E $0,desc[$1][$2]", (check,), ("desc", "data"), "load"))
    period = max(24, len(parity))
    for i in range(count):
        op, dest = ops[i % len(ops)], f"out{i % period}"
        regs[dest] = Reg()
        pins[dest] = 50 + 2 * (i % period) + int(parity[i % len(parity)])
        text, inputs = ("$0,$1,$2", ("a", "b")) if op == "HADD2" else (
            "$0,$1,$2,$3", ("a", "b", "c"))
        body.append(Inst(f"op{i}", f"{op} {text}", (dest,), inputs))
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
        mod.device_write(data, struct.pack("<I", 0x12345678) * 32)
        samples = []
        for rep in range(17):
            mod.launch("rfwb", grid=(1,), block=(32,), args=[out, data])
            mod.synchronize()
            record = mod.device_read(out, 32 * 32)
            elapsed = []
            for t0, t1, check in struct.iter_unpack("<QQI12x", record):
                if check != 0x12345678:
                    raise AssertionError(f"unexpected LDG value {check:#x}")
                elapsed.append(t1 - t0)
            if rep:
                samples.append(statistics.median(elapsed))
        return statistics.median(samples)
    finally:
        mod.devmem_free(data)
        mod.devmem_free(out)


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
