"""GH100 scalar/FP64 Ra recurrences for the 'fp64' suite in probe_b200_raw_recheck."""
import math
import struct
from functools import cache
from itertools import product

from probe_alu_to_imad_raw import PROLOGUE, SETTLE, STORE
from probe_scalar_raw_chain_recheck import MIXED

FP64 = ("DADD", "DMUL", "DFMA")
SCALAR = ("IADD3", "FADD", "FFMA", "IMAD", "HADD2")
MASK = 0xffffffff
GAPS = (15, *range(1, 13))
PAIRS = 256


def bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def double(word):
    return struct.unpack("<d", struct.pack("<Q", word))[0]


def directions():
    for d, s in product(FP64, SCALAR):
        for half in ("lo", "hi"):
            yield d, s, half
            yield s, d, half
    for p, q in product(FP64, repeat=2):
        yield p, q, "pair"


def operands(half, pad):
    # The scalar word lies in a binade where each selected scalar adds one bit.
    scalar = (0x3f803c00, 0x3fa03c40)[pad % 2]
    seed = (scalar << 32 | 0x32415678) if half == "hi" else (0x3ff00000 << 32 | scalar)
    stride = {"lo": 1, "hi": 1 << 32, "pair": (1 << 32) + 1}[half]
    return seed, math.ulp(double(seed)) * stride, 1.0 + 2.0**-52 * stride


@cache
def reference(p, q, half, pad, independent):
    seed, step, factor = operands(half, pad)
    shift = 32 if half == "hi" else 0

    def advance(op, word):
        if op == "DMUL":
            return bits(double(word) * factor)
        if op in ("DADD", "DFMA"):
            # DFMA multiplies by exactly one, then adds the same step as DADD.
            return bits(double(word) + step)
        # Scalar writes preserve the initialized sibling word in their destination.
        val = ((word >> shift) & MASK) + 1
        return (seed & ~(MASK << shift)) | (val << shift)

    result = seed
    for _ in range(PAIRS):
        produced = advance(p, result)
        result = advance(q, seed if independent else produced)
    return result


def instruction(op, dst, src, half):
    if op not in FP64:
        offset = int(half == "hi")
        return MIXED[op].format(dst=f"R{dst+offset}", src=f"R{src+offset}")
    dest_pair = f"{{R{dst},R{dst+1}}}"
    src_pair = f"{{R{src},R{src+1}}}"
    args = {"DADD": "{R36,R37}", "DMUL": "{R38,R39}",
            "DFMA": "{R28,R29}, {R36,R37}"}[op]
    return f"{op} {dest_pair}, {src_pair}, {args}"


def program(p, q, half, gap, pad, y, independent):
    seed, step, factor = operands(half, pad)
    regs = {25: 0x34000000, 26: 0x3f800000, 27: 0x1400, 80: PAIRS // 16}
    for reg, word in ((28, bits(1.0)), (36, bits(step)), (38, bits(factor)),
                      (40, seed), (42, seed), (50, seed)):
        regs[reg], regs[reg+1] = word & MASK, word >> 32
    prod = instruction(p, 40, 50, half)
    cons = instruction(q, 50, 42 if independent else 40, half)
    return (PROLOGUE + [f"MOV32I R{r}, {v:#x};{SETTLE}" for r, v in regs.items()]
            + ["NOP;[7:7:{}:1:1]"] * pad
            + ["CS2R {R32,R33}, SR_CLOCKLO;[7:7:{}:5:0]", "#def_label(loop)"]
            + [f"{prod};[7:7:{{}}:{gap}:{y}]", f"{cons};[7:7:{{}}:15:1]"] * 16
            + [f"IADD32I R80, PT, R80, -0x1;{SETTLE}",
               "ISETP.NE.AND P0, PT, R80, RZ, PT;[7:7:{}:13:1]",
               "@P0 BRA #label(loop);[7:7:{}:5:1]",
               "CS2R {R34,R35}, SR_CLOCKLO;[7:7:{}:8:1]",
               f"IADD3 R62, R34, -R32, RZ;{SETTLE}",
               f"{STORE}], R50;{SETTLE}", f"{STORE}+4], R51;{SETTLE}",
               f"{STORE}+8], R62;{SETTLE}"])


def matrix(shell, reps, module, per_lane_store, sample):
    for p, q, half in directions():
        rows = []
        for gap, pad, independent in product(GAPS, range(2), (False, True)):
            for y in ((1, 0) if pad == 0 and 4 <= gap <= 10 else (1,)):
                lines = program(p, q, half, gap, pad, y, independent)
                expected = reference(p, q, half, pad, independent)
                with module(shell, per_lane_store(lines)) as mod:
                    for lanes in (1, 32):
                        hist = sample(mod, lanes, reps, False, count_lanes=True)
                        if any(not 0 < dt < 10000000 or ((independent or gap == 15)
                               and lo | hi << 32 != expected) for lo, hi, dt, n in hist):
                            raise ValueError((p, q, half, gap, pad, independent, lanes, expected, hist))
                        rows.append(dict(p=p, q=q, half=half, gap=gap, pc_pad=pad, y=y,
                                         independent=independent, lanes=lanes,
                                         expected=expected, hist=hist))
        yield rows
