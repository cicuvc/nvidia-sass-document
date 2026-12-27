"""Agent-driven order changes within the full function's allocation and timing."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg


def example():
    return Kernel("blocks", (), {v: Reg() for v in "abcdefghx"}, (
        Block("entry", (
            Inst("a", "MOV32I $0, 1", ("a",)),
            Inst("b", "IADD $0,PT,$1,1", ("b",), ("a",)),
            Inst("c", "MOV32I $0, 2", ("c",)),
            Inst("d", "IADD $0,PT,$1,2", ("d",), ("c",)),
            Inst("jump", "BRA #label(tail)", effect="branch"),
        ), ("tail",)),
        Block("tail", (
            Inst("e", "IADD $0,PT,$1,3", ("e",), ("b",)),
            Inst("f", "IADD $0,PT,$1,4", ("f",), ("e",)),
            Inst("g", "IADD $0,PT,$1,5", ("g",), ("d",)),
            Inst("h", "IADD $0,PT,$1,6", ("h",), ("g",)),
            Inst("x", "IADD $0,PT,$1,$2", ("x",), ("f", "h")),
            Inst("ret", "EXIT", effect="branch"),
        )),
    ))


def apply(s, *edits):
    return s.dispatch({"op": "apply", "base": s.revision, "edits": list(edits)})


class BlockOrders(unittest.TestCase):
    def test_partial_orders_and_patch(self):
        k = example()
        s = Session(k)
        before = s.revision
        edit = {"op": "order", "block": "tail"}
        first, = s.dispatch({"op": "preview", "candidates": [[edit]]})["candidates"]
        self.assertTrue(first["ok"], first.get("error"))
        self.assertEqual(s.revision, before)
        self.assertLess(first["delta"]["static_stall_sum"], 0)
        self.assertEqual(first, apply(s, edit))
        self.assertEqual(s.kernel.blocks[0], k.blocks[0])
        self.assertEqual(s.compiled.ids[5:9], ("e", "g", "f", "h"))
        old = s.kernel.blocks[1]
        second = apply(s, {"op": "order", "block": "entry"})
        self.assertLess(second["delta"]["static_stall_sum"], 0)
        self.assertEqual(s.kernel.blocks[1], old)
        self.assertEqual(s.compiled.ids[:4], ("a", "c", "b", "d"))
        replay = Session(k)
        result = replay.dispatch(s.dispatch({"op": "patch"})["patch"])
        self.assertEqual(result["revision"], s.revision)
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)

    def test_locks_and_validation(self):
        k = example()
        s = Session(k)
        result = apply(s, {"op": "lock", "id": "f"}, {"op": "order", "block": "tail"})
        self.assertTrue(result["ok"])
        self.assertEqual(s.kernel, k)
        before = s.revision
        for fields in ({"block": False}, {"block": None}, {"block": 0}, {"block": "missing"},
                       {"strategy": "source", "block": "unknown"},
                       {"strategy": "pressure", "pressure_file": []},
                       {"strategy": "default", "pressure_file": "R"}):
            bad = apply(s, {"op": "order", **fields})
            self.assertEqual(bad["kind"], "invalid_edit")
            self.assertEqual(s.revision, before)
        for file in ("R", "P", "UR"):
            trial = apply(s, {"op": "order", "strategy": "pressure", "pressure_file": file,
                              "block": "entry"})
            self.assertTrue(trial["ok"], trial.get("error"))
            self.assertEqual(s.kernel.blocks[1], k.blocks[1])


if __name__ == "__main__":
    unittest.main()
