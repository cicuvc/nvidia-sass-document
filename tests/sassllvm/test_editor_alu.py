"""Check admitted integer rewrites against real sm_120 results for fixed inputs."""
from itertools import product
import os
from pathlib import Path
from random import Random
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.editor_sequences import sequence
from sassllvm.model import Block, Inst, Kernel, Reg
from test_editor_gpu import run


MASK = 0xffffffff


def expressions():
    """Build constant-expression proofs from independent host computations."""
    rng = Random(41)
    for direction, fmt, wrap, hi, k in product("LR", ("S32", "U32"), ("", ".W"), ("", ".HI"), range(64)):
        a, b = rng.getrandbits(32), rng.getrandbits(32)
        load = f"MOV32I $t0,{a}; MOV32I $t1,{b}; "
        word = a | (b << 32)
        if fmt == "S32" and b >> 31:
            word -= 1 << 64
        count = k & 31 if wrap else min(k, 32)
        shifted = word << count if direction == "L" else word >> count
        result = (shifted >> 32 if hi else shifted) & MASK
        yield result, load + f"SHF.{direction}{wrap}.{fmt}{hi} $0,$t0,{k},$t1", 2

    for lut in range(256):
        a, b, c = (rng.getrandbits(32) for _ in range(3))
        load = f"MOV32I $t0,{a}; MOV32I $t1,{b}; MOV32I $t2,{c}; "
        bits = 0
        for i in range(32):
            index = ((a >> i & 1) << 2) | ((b >> i & 1) << 1) | (c >> i & 1)
            bits |= ((lut >> index) & 1) << i
        second = "$t1" if lut % 2 else str(b)
        yield bits, load + f"LOP3.LUT $0,$t0,{second},$t2,{lut},!PT", 3

        selector = rng.getrandbits(16)
        data = struct.pack("<II", a, b)
        bits = 0
        for i in range(4):
            nibble = selector >> (4 * i) & 15
            value = data[nibble & 7]
            if nibble & 8:
                value = 255 if value >= 128 else 0
            bits |= value << (8 * i)
        yield bits, load + f"PRMT $0,$t0,{selector},$t1", 3

        if lut % 2:
            yield (a - b) & MASK, load + "IADD $0,PT,$t0,-$t1", 3
            yield (a - b + c) & MASK, load + "IADD3 $0,$t0,-$t1,$t2", 3
            yield (a * b + c) & MASK, load + f"IMAD $0,$t0,{b},$t2", 3
        else:
            yield (a + b) & MASK, load + f"IADD $0,PT,$t0,{b}", 3
            yield (a + b + c) & MASK, load + f"IADD3 $0,$t0,{b},$t2", 3
            yield (a * b + c) & MASK, load + f"IMAD $0,$t0,$t1,{c}", 3


def checked_kernel(items):
    regs = {"ptr": Reg("R", 2)}
    insts = [Inst("ptr", "LDC.64 $0,#param(out)", ("ptr",))]
    for i, (val, body, temps) in enumerate(items):
        site = f"x{i}"
        regs[site] = Reg()
        original = Inst(site, f"MOV32I $0,{val}", (site,))
        edit = dict(op="rewrite", id=site, sass=body, temps=temps)
        replacement, proof = sequence(original, regs, edit)
        regs.update(dict.fromkeys(proof["scratch"], Reg()))
        insts.append(replacement)
        insts.append(Inst(f"store{i}", f"STG.E [$0+{4*i:#x}],$1", (), ("ptr", site), "store"))
    insts.append(Inst("ret", "EXIT", effect="branch"))
    return Kernel("alu", (("out", 8),), regs, (Block("entry", tuple(insts)),))


class IntegerRewrites(unittest.TestCase):
    def test_constant_expressions_and_physical_execution(self):
        corpus = list(expressions())
        self.assertEqual(len(corpus), 2304)
        for start in range(0, len(corpus), 96):
            items = corpus[start:start + 96]
            kernel = checked_kernel(items)
            if os.environ.get("SASSLLVM_GPU") != "1":
                continue
            if os.environ.get("SASSLLVM_STRESS") != "1" and start not in (0, 960, 2208):
                continue
            expected = struct.pack(f"<{len(items)}I", *(item[0] for item in items))
            for mode in ("default", "tuned"):
                s = Session(kernel, schedule_mode=mode, bank_aware=False)
                output = run(s, expected, 1)
                for (want, body, _), (got,) in zip(items, struct.iter_unpack("<I", output), strict=True):
                    self.assertEqual(got, want, f"{mode} {body}")


if __name__ == "__main__":
    unittest.main()
