"""Exact bitwise rewrite proofs, counterexamples and differential execution."""
import json
import os
from pathlib import Path
from random import Random
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_sequences import SequenceError, Unproved, sequence
from sassllvm.editor_validation import ValidationError, find_semu
from sassllvm.model import Inst, Reg


MASK = (1 << 32) - 1


def rewrite(old, new, *, uses=("x", "y"), temps=0):
    inst = Inst("expr", old, ("out",), uses)
    regs = dict.fromkeys((*uses, "out"), Reg())
    return sequence(inst, regs, {"op": "rewrite", "id": "expr", "sass": new, "temps": temps})


def lookup(table, x, y, z):
    value = 0
    for n in range(32):
        index = 4 * ((x >> n) & 1) + 2 * ((y >> n) & 1) + ((z >> n) & 1)
        value |= ((table >> index) & 1) << n
    return value


class BitProof(unittest.TestCase):
    def test_every_truth_table_and_witness(self):
        for table in range(256):
            a = f"LOP3.LUT $0,$1,$2,$3,{table},!PT"
            swapped = sum(((table >> i) & 1) << int(f"{i:03b}"[::-1], 2) for i in range(8))
            b = f"LOP3.LUT $0,$3,$2,$1,{swapped},!PT"
            _, proof = rewrite(a, b, uses=("x", "y", "z"))
            self.assertGreaterEqual(proof["nodes"], 96)
            bad = table ^ (1 << (table % 8))
            with self.assertRaises(Unproved) as ctx:
                rewrite(a, f"LOP3.LUT $0,$1,$2,$3,{bad},!PT", uses=("x", "y", "z"))
            witness = ctx.exception.witness
            self.assertIsNotNone(witness)
            inputs = witness["inputs"]
            self.assertEqual(witness["expected"], lookup(table, **inputs))
            self.assertEqual(witness["actual"], lookup(bad, **inputs))
            self.assertNotEqual(witness["expected"], witness["actual"])

    def test_funnel_orientation_sign_and_wrap(self):
        x, y = 0x01234567, 0x89abcdef
        word = (y << 32) | x
        prefix = f"MOV32I $t0,{x}; MOV32I $t1,{y}; "
        for fmt in ("S32", "U32"):
            source = word - (1 << 64) if fmt == "S32" else word
            for count in (0, 1, 8, 15, 31, 32, 33, 40, 63):
                for wrap, k in (("", min(count, 32)), (".W", count % 32)):
                    for direction, shifted in (("L", source << k), ("R", source >> k)):
                        for half, value in (("", shifted), (".HI", shifted >> 32)):
                            ref = f"MOV32I $0,{value & MASK}"
                            op = f"SHF.{direction}{wrap}.{fmt}{half} $0,$t0,{count},$t1"
                            with self.subTest(op=op):
                                rewrite(ref, prefix + op, uses=(), temps=2)

    def test_byte_selection_and_sign_extension(self):
        x, y = 0x8976ba54, 0xcd32ef10
        data = struct.pack("<II", x, y)
        prefix = f"MOV32I $t0,{x}; MOV32I $t1,{y}; "
        for selector in range(16):
            byte = data[selector % 8]
            if selector >= 8:
                byte = 255 if byte >= 128 else 0
            rewrite(f"MOV32I $0,{byte * 0x01010101}",
                    prefix + f"PRMT $0,$t0,{selector * 0x1111},$t1", uses=(), temps=2)

    def test_low_shift_and_add_polynomial_proof(self):
        for fmt in ("S32", "U32"):
            for count in range(64):
                for wrap, k in (("", min(count, 32)), (".W", count % 32)):
                    source = f"SHF.L{wrap}.{fmt} $0,$1,{count},$2; IADD $0,PT,$0,$2"
                    scale = (1 << k) & MASK
                    _, proof = rewrite(source, f"IMAD $0,$1,{scale:#x},$2")
                    self.assertIn("terms", proof)
                    with self.assertRaises(Unproved) as ctx:
                        rewrite(source, f"IMAD $0,$1,{scale ^ 1:#x},$2")
                    self.assertIsNotNone(ctx.exception.witness)

    def test_mixed_low_arithmetic_and_shared_variables(self):
        rewrite("IADD $0,PT,$1,$2", "SHF.L.U32 $0,$1,1,RZ", uses=("x", "x"))
        rewrite("IMAD $0,$1,8,$2", "SHF.L.U32 $0,$1,3,RZ; IADD $0,PT,$0,$2")
        rewrite("IADD $0,PT,$1,-$2", "LOP3.LUT $0,$2,RZ,RZ,0x0f,!PT; IADD3 $0,$0,1,$1")
        rewrite("IADD3 $0,$1,$2,$3", "IADD $0,PT,$2,$1; IADD $0,PT,$0,$3; "
                "LOP3.LUT $0,$0,0xffffffff,RZ,0xc0,!PT", uses=("x", "y", "z"))
        with self.assertRaises(Unproved) as ctx:
            rewrite("IADD $0,PT,$1,$2", "LOP3.LUT $0,$1,$2,RZ,0x3c,!PT")
        w = ctx.exception.witness
        x, y = w["inputs"]["x"], w["inputs"]["y"]
        self.assertEqual((w["expected"], w["actual"]), ((x + y) & MASK, x ^ y))
        self.assertNotEqual(w["expected"], w["actual"])

    def test_limits_are_inconclusive(self):
        for program in ("BREV $0,$1; IADD $0,PT,$0,$1",
                        "IMAD $0,$1,$2,RZ; BREV $0,$0"):
            with self.assertRaises(Unproved) as ctx:
                rewrite("MOV $0,$1", program)
            self.assertIsNone(ctx.exception.witness)

    def test_strict_encoding_subset(self):
        for text in ("LOP3.LUT $0,$1,RZ,RZ,0x100,!PT", "LOP3.LUT $0,$1,RZ,RZ,0xff,P0",
                     "LOP3.LUT.POR P0,$0,$1,RZ,RZ,0xff,!PT", "LOP3.LUT $0,~$1,RZ,RZ,0x0f,!PT",
                     "PRMT $0,$1,0x10000,RZ", "PRMT $0,$1,$2,RZ", "PRMT.B4E $0,$1,7,RZ",
                     "SHF.R.U64 $0,$1,0,$2", "SHF.R.S32 $0,$1,64,$2",
                     "SHF.L.U32 $0,$1,-1,RZ", "SHF.L.U32 $0,$1,$2,RZ",
                     "BREV $0,R4", "BREV $0,$1 // annotation", "BREV $1,$0"):
            with self.subTest(text=text), self.assertRaises(SequenceError) as ctx:
                rewrite("MOV $0,$1", text)
            self.assertNotIsInstance(ctx.exception, Unproved)


SOURCE = """
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.bswap.i32(i32)
declare i32 @llvm.bitreverse.i32(i32)
define void @bits(ptr %out, ptr %xs, ptr %ys) {
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %i = zext i32 %t to i64
  %px = getelementptr i32, ptr %xs, i64 %i
  %py = getelementptr i32, ptr %ys, i64 %i
  %x = load i32, ptr %px, align 4
  %y = load i32, ptr %py, align 4
  %dest = getelementptr i32, ptr %out, i64 %i
  %s = add i32 %x, %y
  store i32 %s, ptr %dest, align 4
  %dest1 = getelementptr i32, ptr %dest, i64 128
  %lsr = lshr i32 %x, 16
  store i32 %lsr, ptr %dest1, align 4
  %dest2 = getelementptr i32, ptr %dest, i64 256
  %asr = ashr i32 %y, 16
  store i32 %asr, ptr %dest2, align 4
  %dest3 = getelementptr i32, ptr %dest, i64 384
  %rev = call i32 @llvm.bitreverse.i32(i32 %x)
  store i32 %rev, ptr %dest3, align 4
  %dest4 = getelementptr i32, ptr %dest, i64 512
  %bs = call i32 @llvm.bswap.i32(i32 %y)
  store i32 %bs, ptr %dest4, align 4
  %dest5 = getelementptr i32, ptr %dest, i64 640
  %xor = xor i32 %x, %y
  store i32 %xor, ptr %dest5, align 4
  ret void
}
"""

EDITS = {
    "IADD": (2, "LOP3.LUT $t0,$1,$2,RZ,0x3c,!PT; LOP3.LUT $t1,$1,$2,RZ,0xc0,!PT; "
             "SHF.L.U32 $t1,$t1,1,RZ; IADD $0,PT,$t0,$t1"),
    "SHR": (0, "PRMT $0,$1,0x4432,RZ"),
    "ASR": (0, "PRMT $0,$1,0xbb32,RZ"),
    "BREV": (0, "BREV $0,$1; BREV $0,$0; BREV $0,$0"),
    "BSWAP": (0, "PRMT $0,$1,0x2301,RZ; SHF.R.W.U32 $0,$0,16,$0"),
    "LOP3": (1, "LOP3.LUT $t0,$1,$2,RZ,0xfc,!PT; LOP3.LUT $0,$1,$2,RZ,0xc0,!PT; "
             "LOP3.LUT $0,$t0,$0,RZ,0x30,!PT"),
}


def vector():
    rng = Random(78)
    x = [0, 1, MASK, 1 << 31] + [rng.getrandbits(32) for _ in range(124)]
    y = [MASK, 1 << 31, 1, 0] + [rng.getrandbits(32) for _ in range(124)]
    out = [(a + b) & MASK for a, b in zip(x, y)]
    out += [a >> 16 for a in x]
    out += [((b if b < 1 << 31 else b - (1 << 32)) >> 16) & MASK for b in y]
    out += [int(f"{a:032b}"[::-1], 2) for a in x]
    out += [int.from_bytes(b.to_bytes(4, "little"), "big") for b in y]
    out += [a ^ b for a, b in zip(x, y)]
    return {"block": [128], "args": [{"buffer": v} for v in ("out", "x", "y")],
            "buffers": {"out": {"size": 4 * len(out)},
                        "x": {"hex": struct.pack("<128I", *x).hex(), "readonly": True},
                        "y": {"hex": struct.pack("<128I", *y).hex(), "readonly": True}},
            "expected": {"out": struct.pack("<768I", *out).hex()}}


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.k = select_ir(SOURCE)
        ids = {i.origin: i.id for i in cls.k.instructions}
        cls.edits = [{"op": "rewrite", "id": ids[origin], "temps": n, "sass": body}
                     for origin, (n, body) in EDITS.items()]

    def test_rewrite_replay_restore_and_rollback(self):
        s = Session(self.k)
        rev = s.revision
        bad = [*self.edits[:-1], dict(self.edits[-1], sass="MOV $0,$1", temps=0)]
        trial = s.dispatch({"op": "preview", "candidates": [bad, self.edits]})
        rejected, accepted = trial["candidates"]
        self.assertEqual(rejected["kind"], "equivalence")
        self.assertIsNotNone(rejected["counterexample"])
        self.assertTrue(accepted["ok"], accepted.get("error"))
        self.assertEqual(len(accepted["proofs"]), len(self.edits))
        self.assertTrue(all(item["nodes"] > 0 for item in accepted["proofs"].values()))
        self.assertEqual(s.revision, rev)
        result = s.dispatch({"op": "apply", "base": rev, "edits": self.edits})
        self.assertEqual(accepted["revision"], result["revision"])
        replay = Session(self.k)
        saved = json.loads(json.dumps(s.dispatch({"op": "patch"})["patch"]))
        self.assertTrue(replay.dispatch(saved)["ok"])
        self.assertEqual(s.compiled.cubin, replay.compiled.cubin)
        restore = [{"op": "restore", "id": e["id"]} for e in self.edits]
        self.assertEqual(s.dispatch({"op": "apply", "base": s.revision, "edits": restore})["revision"], rev)

    def check(self, backend, mode):
        s = Session(self.k, allow_execution=backend, schedule_mode=mode)
        result = s.dispatch({"op": "validate", "base": s.revision, "edits": self.edits, "cases": [vector()]})
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["cases"][0]["buffers"]["out"]["candidate_expected"])

    def test_semu(self):
        try:
            find_semu()
        except ValidationError as error:
            self.skipTest(str(error))
        self.check("semu", "default")

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_gpu(self):
        for mode in ("default", "tuned"):
            self.check("gpu", mode)


if __name__ == "__main__":
    unittest.main()
