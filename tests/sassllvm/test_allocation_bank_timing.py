"""Opt-in device timing probe. Run on an otherwise idle sm_120.

SASSLLVM_TIMING=1 python3 -m unittest discover -s tests/sassllvm -p '*bank_timing.py'
"""

import os
import statistics
import struct
import unittest

from assembler import CudaModule
from sassllvm.allocation_banks import evaluate_banks
from sassllvm.compiler import select_ir
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel


def stream(n):
    # Keep b live across the measured region. Pin a and b to R0 and R1 so
    # that first-fit coloring picks an even number for c. Each lane stores
    # its own pair of timestamps, outside the measured region.
    body = "FADD RZ,$0,$1; " * n
    kernel = select_ir("""
        declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
        define void @rfprobe(ptr %out, i32 %a, i32 %b, i32 %c) {
          ; Consume all argument loads before reading the clock. Rotate
          ; slots so no reuse hit can come from this warmup.
          call void asm sideeffect "IADD3 RZ,$1,$2,$0;", "r,r,r"(i32 %a, i32 %c, i32 %b)
          %t0 = call i64 asm sideeffect "CS2R $0, SR_CLOCKLO;", "=l"()
          call void asm sideeffect "BODY", "r,r"(i32 %a, i32 %c)
          %t1 = call i64 asm sideeffect "CS2R $0, SR_CLOCKLO;", "=l"()
          call void asm sideeffect "MOV RZ,$0;", "r"(i32 %b)
          %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
          %idx = zext i32 %tid to i64
          %p0 = getelementptr i64, ptr %out, i64 %idx
          %p1 = getelementptr i64, ptr %p0, i64 32
          store i64 %t0, ptr %p0, align 8
          store i64 %t1, ptr %p1, align 8
          ret void
        }""".replace("BODY", body))
    a = next(i for i in kernel.instructions if i.text.startswith("FADD"))
    b = next(i for i in kernel.instructions if i.text.startswith("MOV RZ"))
    return kernel, {a.uses[0]: 0, b.uses[0]: 1}


def collector_stream(n):
    # Ra reads A A C C ... . Both Rb and Rc alternate two different
    # words of one fixed bank, so they can never get a reuse hit.
    extra = ("even0", "odd0", "even1", "odd1")
    regs = {v: Reg() for v in ("a", "b", "c", "tid", *extra)}
    regs.update({v: Reg("R", 2) for v in ("output", "t0", "t1", "addr")})
    regs["desc"] = Reg("UR", 2)
    body = "; ".join(f"FFMA RZ,${i//2%2},${2+2*(i%2)},${3+2*(i%2)}" for i in range(n))
    ops = (
        Inst("desc", "LDCU.64 $0,#spec_const(SLOT_DEFAULT_CDESC)", ("desc",)),
        Inst("output", "LDC.64 $0,#param(output)", ("output",)),
        *(Inst(v, f"LDC $0,#param({v})", (v,)) for v in "abc"),
        *(Inst(v, "MOV32I $0,0x40000000", (v,)) for v in extra),
        Inst("warm", "IADD3 RZ,$0,$1,$2", uses=("c", "b", "a")),
        Inst("t0", "CS2R $0,SR_CLOCKLO", ("t0",)),
        Inst("body", body, uses=("a", "c", *extra), effect="inline"),
        Inst("t1", "CS2R $0,SR_CLOCKLO", ("t1",)),
        Inst("hold", "MOV RZ,$0", uses=("b",)),
        Inst("tid", "S2R $0,SR_TID.X", ("tid",)),
        Inst("addr", "IMAD.WIDE.U32 $0,$1,8,$2", ("addr",), ("tid", "output")),
        Inst("write0", "STG.E.64 desc[$0][$1],$2", uses=("desc", "addr", "t0"), effect="store"),
        Inst("write1", "STG.E.64 desc[$0][$1+0x100],$2",
             uses=("desc", "addr", "t1"), effect="store"),
        Inst("exit", "EXIT", effect="branch"),
    )
    params = (("output", 8), ("a", 4), ("b", 4), ("c", 4))
    pins = {"a": 0, "b": 1, "output": 8, "t0": 10, **dict(zip(extra, range(4, 8)))}
    return Kernel("rfprobe", params, regs, (Block("entry", ops),)), pins


def sample(cubin):
    module = CudaModule(cubin)
    output = module.devmem_alloc(32 * 16)
    times = []
    try:
        for rep in range(13):
            module.launch("rfprobe", grid=(1,), block=(32,),
                          args=[output, 0x3f800000, 0x3f000000, 0x40000000])
            module.synchronize()
            stamps = struct.unpack("<64Q", module.device_read(output, 32 * 16))
            if rep:
                times.append(stamps[32] - stamps[0])
    finally:
        module.devmem_free(output)
    return statistics.median(times)


@unittest.skipUnless(os.environ.get("SASSLLVM_TIMING") == "1",
                     "requires sass-llc and an idle sm_120")
class ReadBankTiming(unittest.TestCase):
    def test_two_intervening_reads(self):
        lengths = (128, 256, 512, 1024)
        samples = {False: [], True: []}
        for n in lengths:
            k, pins = collector_stream(n)
            for aware in samples:
                image = compile_kernel(k, pins=pins, bank_aware=aware)
                self.assertEqual(image.allocation.bindings["c"], 3 if aware else 2)
                costs = [row for row, site in zip(evaluate_banks(image.machine).instructions,
                                                  image.ids, strict=True) if site == "body"]
                self.assertEqual(sum(r.conflicts for r in costs), n)
                self.assertEqual(sum(r.hot_conflicts for r in costs), 1 if aware else n // 2)
                samples[aware].append(sample(image.cubin))
        slopes = {}
        for aware, times in samples.items():
            slope, _ = statistics.linear_regression(lengths, times)
            slopes[aware] = slope
            print(f"interleaved bank_aware={aware} clocks={times} cycles/op={slope:.4f}")
        self.assertLess(slopes[True], slopes[False])

    def test_end_to_end(self):
        lengths = (128, 256, 512, 1024)
        modes = ((False, False), (True, False), (False, True), (True, True))
        samples = {mode: [] for mode in modes}
        for n in lengths:
            kernel, pins = stream(n)
            for aware, reuse in modes:
                result = compile_kernel(kernel, pins=pins, bank_aware=aware, reuse=reuse)
                report = evaluate_banks(result.machine)
                costs = [row for row, inst in zip(report.instructions, result.machine.instructions)
                         if inst.mnemonic == "FADD"]
                self.assertEqual(len(costs), n)
                self.assertEqual(sum(c.conflicts for c in costs), 0 if aware else n)
                self.assertEqual(sum(c.hot_conflicts for c in costs),
                                 0 if aware else (1 if reuse else n))
                samples[aware, reuse].append(sample(result.cubin))
        slopes = {}
        for (aware, reuse), values in samples.items():
            slope, _ = statistics.linear_regression(lengths, values)
            slopes[aware, reuse] = slope
            print(f"bank_aware={aware} reuse={reuse} clocks={values} cycles/op={slope:.4f}")
        self.assertLess(slopes[True, False], slopes[False, False])
        self.assertLess(slopes[False, True], slopes[False, False])
