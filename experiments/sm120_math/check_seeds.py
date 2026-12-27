#!/usr/bin/env python3
"""Check all normalized high-word seeds used in the binary64 algorithms."""
from array import array
import sys

from differential import compile_ir
from test_codegen_gpu import launch


def seeds(op, exponent):
    start = (1023 + exponent) << 20
    ir = f"""
    declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
    declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
    define void @seed(ptr %dst) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %b = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
      %row = mul i32 %b, 256
      %i = add i32 %row, %t
      %x = add i32 %i, {start}
      %r = call i32 asm "MUFU.{op} $0, $1;", "=r,r"(i32 %x)
      %p = getelementptr i32, ptr %dst, i32 %i
      store i32 %r, ptr %p
      ret void
    }}
    """
    image = compile_ir(ir)
    raw, = launch(image, [bytes(4 << 20)], grid=4096, block=256)
    words = array("I", raw)
    if sys.byteorder != "little":
        words.byteswap()
    return words


def check(op, exponent):
    power = 1 if op == "RCP64H" else 2
    # The entire low input word is invisible to MUFU. For a fixed high
    # word, bound x * r**power at both ends using exact integer arithmetic.
    unit = 1 << 20
    one = unit * (2*unit)**power
    worst = 0
    for x, word in enumerate(seeds(op, exponent), unit):
        if not 1022 << 20 <= word <= 1023 << 20:
            raise ValueError(f"unexpected seed {word:#x} at {x:#x}")
        r = word - (1021 << 20)
        factor = (r**power) << exponent
        worst = max(worst, one - x * factor, (x+1) * factor - one)
    print(f"{op} exponent {exponent}   1,048,576 intervals   max |1 - x*r^{power}| <= {worst/one:.10g}")
    return (worst << 18) < one


if __name__ == "__main__":
    checks = [check("RCP64H", 0), check("RSQ64H", 0), check("RSQ64H", 1)]
    sys.exit(0 if all(checks) else 1)
