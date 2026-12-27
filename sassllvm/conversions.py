"""Select scalar conversion formats and expose equivalent pipe choices."""
from __future__ import annotations


def conversion(op, imm, ftz):
    dst, src, signed = imm
    sign = "S" if signed else "U"
    family = op.partition("_")[0]
    if family in ("BF2F", "F2BF"):
        mode = ".FTZ" if ftz and 32 in (dst, src) else ""
        fmt = f"F{dst}.BF16" if family == "BF2F" else f"BF16.F{src}"
        return (f"F2F.{fmt}{mode} $0, $1",)
    if family == "BF2I":
        return (f"F2I.{sign}{dst}.BF16.TRUNC $0, $1",)
    if family == "I2BF":
        return (f"I2F.BF16.{sign}{src} $0, $1",)
    if family == "F2I":
        # LLVM converts towards zero. All inputs defined by fpto[su]i fit
        # the destination. A denormal input also always truncates to zero.
        return (f"F2I.{sign}{dst}.F{src}.TRUNC $0, $1",)
    if family == "I2F":
        suffix = f".F{dst}.{sign}{src} $0, $1"
        if dst == src == 32:
            return ("I2FP" + suffix, "I2F" + suffix)
        return ("I2F" + suffix,)
    if family == "F2F":
        # F2F.F32.F16.FTZ on GB202 flushes *half* subnormals too.
        # They widen to normal floats. Conversely every FP32 subnormal
        # rounds to a signed half zero without flushing any half results.
        mode = ".FTZ" if ftz and {dst, src} == {32, 64} else ""
        return (f"F2F.F{dst}.F{src}{mode} $0, $1",)
    raise ValueError(f"unknown conversion {op}")
