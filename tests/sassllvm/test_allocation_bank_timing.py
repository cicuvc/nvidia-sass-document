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
