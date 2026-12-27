"""Single-output region contracts, comparison, reversible fusion and execution."""
from dataclasses import replace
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
from sassllvm.editor_validation import ValidationError, find_semu
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import STRATEGIES


def arithmetic():
    return Kernel("fusion", (), {name: Reg() for name in "abcxy"}, (Block("entry", (
        Inst("mul", "IMAD $0,$1,$2,RZ", ("x",), ("a", "b"), alternatives=("IMAD $0,$2,$1,RZ",)),
        Inst("add", "IADD $0,PT,$1,$2", ("y",), ("x", "c"), alternatives=("IADD3 $0,$1,$2,RZ",)),
        Inst("exit", "EXIT", effect="branch"),
    )),))


QUERY = {"op": "region", "ids": ["mul", "add"]}
FUSED = {"op": "rewrite_region", "ids": QUERY["ids"], "uses": ["a", "b", "c"],
         "sass": "IMAD $0,$1,$2,$3"}
RESTORE = {"op": "restore", "id": "add"}


def apply(s, *edits):
    return s.dispatch({"op": "apply", "base": s.revision, "edits": list(edits)})


class Contracts(unittest.TestCase):
    def test_fusion_paging_and_restore(self):
        s = Session(arithmetic())
        first = s.revision
        response = s.dispatch(QUERY)
        self.assertEqual(response["id"], "add")
        self.assertEqual(response["output"], "y")
        self.assertEqual(response["internal"], ["x"])
        edit = response["edit"]
        self.assertEqual(edit["uses"], ["a", "b", "c"])
        self.assertEqual(edit["sass"], "IMAD $t0, $1, $2, RZ; IADD $0, PT, $t0, $3")
        bad = dict(FUSED, sass="IMAD $0,$1,$3,$2")
        trial = s.dispatch({"op": "preview", "candidates": [[bad], [edit], [FUSED]], "focus": "mul"})
        wrong, identity, fused = trial["candidates"]
        self.assertEqual(wrong["kind"], "equivalence")
        self.assertIsNotNone(wrong["counterexample"])
        self.assertEqual(identity["delta"]["emitted_count"], 0)
        self.assertEqual(fused["delta"]["emitted_count"], -1)
        self.assertIsNone(fused["target"])
        self.assertEqual(fused["target_before"]["id"], "mul")
        self.assertEqual(s.revision, first)
        self.assertEqual(apply(s, FUSED)["revision"], fused["revision"])
        hidden = s.dispatch({"op": "inspect", "ids": ["mul"]})
        self.assertEqual(hidden["instructions"][0]["region"], "add")
        self.assertEqual(hidden["instructions"][0]["pcs"], [])
        self.assertEqual(hidden["proofs"]["add"]["sites"], ["mul", "add"])
        self.assertEqual(hidden["order_locks"], ["add", "mul"])
        self.assertNotIn("x", s.compiled.allocation.bindings)
        self.assertEqual(s.compiled.ids, ("add", "exit"))
        replay = Session(arithmetic())
        self.assertTrue(replay.dispatch(json.loads(json.dumps(s.dispatch({"op": "patch"})["patch"])))["ok"])
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)
        for key in STRATEGIES:
            self.assertTrue(apply(s, {"op": "order", "strategy": key})["ok"])
            self.assertEqual(s.compiled.ids, ("add", "exit"))
        self.assertEqual(apply(s, RESTORE)["revision"], first)
        self.assertEqual(list(s.kernel.regs), list(arithmetic().regs))

    def test_restores_current_selection_and_scratch_constraints(self):
        s = Session(arithmetic(), pins={"a": 6, "y": 3})
        self.assertTrue(apply(s, {"op": "select", "id": "mul", "choice": 1},
                              {"op": "select", "id": "add", "choice": 1})["ok"])
        rev, binary = s.revision, s.compiled.cubin
        request = s.dispatch(QUERY)["edit"]
        self.assertIn("$2, $1", request["sass"])
        self.assertIn("IADD3", request["sass"])
        success = apply(s, request, {"op": "pin", "reg": "add.tmp0", "base": 10})
        self.assertTrue(success["ok"], success.get("error"))
        self.assertEqual(s.compiled.allocation.bindings["add.tmp0"], 10)
        self.assertFalse(apply(s, RESTORE)["ok"])
        restored = apply(s, {"op": "unpin", "reg": "add.tmp0"}, RESTORE)
        self.assertEqual(restored["revision"], rev)
        self.assertEqual(s.compiled.cubin, binary)

    def test_live_across_blocks_and_repeated_definition_rejected(self):
        k = arithmetic()
        head = k.blocks[0]
        extra = Inst("other", "IADD $0,PT,$1,1", ("b",), ("x",))
        for op in (extra, replace(extra, defs=("x",), uses=("b",))):
            for split in (True, False):
                body = (*head.instructions[:-1], op, head.instructions[-1])
                blocks = (Block("entry", body[:2], ("tail",)), Block("tail", body[2:])) if split else (
                    Block("entry", body),)
                session = Session(replace(k, blocks=blocks))
                self.assertIn("also referenced", session.dispatch(QUERY)["error"])
                self.assertFalse(apply(session, FUSED)["ok"])
        update = Inst("add", "IADD $0,PT,$1,$2", ("a",), ("x", "a"))
        s = Session(replace(k, blocks=(Block("entry", (head.instructions[0], update, head.instructions[2])),)))
        self.assertIn("redefines", s.dispatch(QUERY)["error"])

    def test_region_cannot_discard_constraints_or_effects(self):
        k = arithmetic()
        self.assertFalse(Session(k, pins={"x": 5}).dispatch(QUERY)["ok"])
        self.assertFalse(Session(replace(k, aliases=(("x", "debug"),))).dispatch(QUERY)["ok"])
        for effect in ("fence", "load", "store", "inline"):
            insts = (replace(k.instructions[0], effect=effect), *k.instructions[1:])
            self.assertFalse(Session(replace(k, blocks=(Block("entry", insts),))).dispatch(QUERY)["ok"])
        s = Session(k)
        for conflict in ({"op": "lock", "id": "mul"},
                         {"op": "bind_operand", "id": "mul", "role": "use", "index": 0, "base": 4},
                         {"op": "require_reuse", "id": "add", "slots": ["Ra"]},
                         {"op": "insert", "id": "pad", "before": "mul", "sass": "NOP"},
                         {"op": "rewrite", "id": "mul", "sass": "IMAD $0,$1,$2,RZ"}):
            self.assertEqual(apply(s, conflict, FUSED)["kind"], "sequence")
        for bad in ([], ["add"], ["add", "mul"], ["mul", "mul"], ["mul", "exit"], ["mul", "unknown"]):
            self.assertFalse(s.dispatch(dict(QUERY, ids=bad))["ok"])
        self.assertFalse(apply(s, dict(FUSED, uses=["b", "a", "c"]))["ok"])
        self.assertEqual(s.dispatch({"op": "patch"})["patch"]["edits"], [])

    def test_locked_region_interactions(self):
        s = Session(arithmetic())
        self.assertTrue(apply(s, FUSED)["ok"])
        rev = s.revision
        for edit in (FUSED, {"op": "lock", "id": "mul"}, {"op": "select", "id": "mul", "choice": 1},
                     {"op": "move", "id": "add", "before": "mul"}, {"op": "restore", "id": "mul"},
                     {"op": "insert", "before": "add", "id": "pad", "sass": "NOP"},
                     {"op": "pin", "reg": "x", "base": 7},
                     {"op": "bind_operand", "id": "add", "role": "def", "index": 0, "base": 3}):
            rejected = apply(s, edit)
            self.assertFalse(rejected["ok"], edit)
            self.assertEqual(s.revision, rev)
        self.assertFalse(s.dispatch(QUERY)["ok"])
        self.assertEqual(apply(s, RESTORE, FUSED)["revision"], rev)


SOURCE = """
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
define void @region(ptr %out, ptr %xs, ptr %ys) {
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %i = zext i32 %t to i64
  %px = getelementptr i32, ptr %xs, i64 %i
  %py = getelementptr i32, ptr %ys, i64 %i
  %x = load i32, ptr %px, align 4
  %y = load i32, ptr %py, align 4
  %dst = getelementptr i32, ptr %out, i64 %i
  %a = lshr i32 %x, 8
  %v = and i32 %a, 65535
  %b = shl i32 %y, 3
  %sum = add i32 %b, %v
  store i32 %sum, ptr %dst, align 4
  ret void
}
"""


def vector(seed):
    rng = Random(seed)
    x = [rng.getrandbits(32) for _ in range(256)]
    y = [rng.getrandbits(32) for _ in range(256)]
    out = [(((a >> 8) & 0xffff) + (b << 3)) & 0xffffffff for a, b in zip(x, y)]
    return {"block": [256], "args": [{"buffer": name} for name in ("out", "x", "y")],
            "buffers": {"out": {"size": 1024},
                        "x": {"hex": struct.pack("<256I", *x).hex(), "readonly": True},
                        "y": {"hex": struct.pack("<256I", *y).hex(), "readonly": True}},
            "expected": {"out": struct.pack("<256I", *out).hex()}}


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class LLVM(unittest.TestCase):
    def compare(self, backend, mode):
        s = Session(select_ir(SOURCE), allow_execution=backend, schedule_mode=mode)
        ids = {i.origin: i.id for i in s.kernel.instructions}
        edits = []
        for first, last, replacement in (("SHR", "LOP3", "PRMT $0,$1,0x4421,RZ"),
                                         ("SHL", "IADD", "IMAD $0,$1,8,$2")):
            info = s.dispatch({"op": "region", "ids": [ids[first], ids[last]]})
            self.assertTrue(info["ok"], info.get("error"))
            edits.append(dict(info["edit"], temps=0, sass=replacement))
        case = vector(391)
        result = s.dispatch({"op": "validate", "base": s.revision, "cases": [case], "edits": edits})
        self.assertTrue(result["ok"], result)
        committed = apply(s, *edits)
        self.assertEqual(committed["revision"], result["candidate_revision"])
        self.assertEqual(committed["delta"]["emitted_count"], -2)
        self.assertIn("PRMT", s.compiled.sass)
        self.assertIn("IMAD ", s.compiled.sass)
        restores = [{"op": "restore", "id": e["ids"][-1]} for e in edits]
        self.assertEqual(apply(s, *restores)["revision"], result["revision"])

    def test_semu(self):
        try:
            find_semu()
        except ValidationError as error:
            self.skipTest(str(error))
        self.compare("semu", "default")

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_gpu(self):
        for mode in ("default", "tuned"):
            self.compare("gpu", mode)


if __name__ == "__main__":
    unittest.main()
