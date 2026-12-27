"""Local views use stable source IDs while keeping whole-function checks."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel


def session():
    return Session(Kernel("pages", (), {v: Reg() for v in "abx"}, (Block("entry", (
        Inst("a", "MOV32I $0,1", ("a",)),
        Inst("b", "MOV32I $0,2", ("b",)),
        Inst("pair", "NOP; IADD $0,PT,$1,$2", ("x",), ("a", "b"), effect="inline",
             alternatives=("NOP; IADD3 $0,$1,$2,RZ",)),
        Inst("ret", "EXIT", effect="branch"),
    )),), pins=(("a", 12),), aliases=(("a", "factor"),)))


class Views(unittest.TestCase):
    def setUp(self):
        self.s = session()

    def test_selected_pages(self):
        full = self.s.dispatch({"op": "inspect"})
        self.assertEqual(full, self.s.dispatch({"op": "inspect", "compact": False}))
        items, offset = [], 0
        while offset is not None:
            page = self.s.dispatch({"op": "inspect", "offset": offset, "limit": 3})
            self.assertEqual(page["page"]["unit"], "selected")
            self.assertEqual(page["page"]["physical_count"], 5)
            self.assertEqual(page["page"]["total"], 4)
            items.extend(page["instructions"])
            offset = page["page"]["next_offset"]
        self.assertEqual(items, full["instructions"])
        first = self.s.dispatch({"op": "inspect", "ids": ["a"]})
        self.assertEqual(first["instructions"], items[:1])
        self.assertEqual(first["aliases"], {"a": "factor"})
        self.assertEqual(first["allocation"]["bindings"], {"a": 12})
        self.assertEqual(first["allocation"]["binding_count"], 3)
        self.assertEqual(list(first["regs"]), ["a"])
        edges = first["blocks"][0]["dependencies"]
        self.assertTrue(any(e["after"] == "pair" for e in edges))
        self.assertTrue(all(e["before"] == "a" for e in edges))
        last = self.s.dispatch({"op": "inspect", "offset": 20})
        self.assertEqual(last["instructions"], [])
        self.assertFalse(last["regs"])
        self.assertEqual(last["hard_pins"], {"a": 12})

    def test_local_queries(self):
        for anchor, expected in [("a", ["a", "b", "pair"]), ("ret", ["b", "pair", "ret"])]:
            info = self.s.dispatch({"op": "inspect", "around": anchor, "limit": 3, "compact": True})
            self.assertEqual([r["id"] for r in info["instructions"]], expected)
            pair = next(r for r in info["instructions"] if r["id"] == "pair")
            self.assertEqual(pair["choice_count"], 2)
            self.assertNotIn("choices", pair)
            self.assertNotIn("dependencies", info["blocks"][0])
            self.assertEqual(pair["pcs"], [2, 3])
        physical = self.s.dispatch({"op": "check", "ids": ["pair", "a"], "around": "pair",
                                    "limit": 2})
        self.assertEqual(physical["page"]["unit"], "physical")
        self.assertEqual(physical["page"]["matching"], 3)
        self.assertEqual(physical["row_count"], 5)
        self.assertEqual([r["pc"] for r in physical["rows"]], [0, 2])
        second = self.s.dispatch({"op": "check", "ids": ["pair"], "offset": 1})
        self.assertEqual([r["part"] for r in second["rows"]], [1])
        self.assertEqual(second["page"]["next_offset"], None)

    def test_compact_physical_metrics(self):
        q = {"op": "check", "scenarios": {"latency": {"*": 12}}}
        normal = self.s.dispatch(q)
        self.assertEqual(normal, self.s.dispatch(dict(q, compact=False)))
        compact = self.s.dispatch(dict(q, around="pair", limit=1, compact=True))
        for k in ("banks", "reuse_marks", "revision", "static_stall_sum"):
            self.assertEqual(compact[k], normal[k])
        self.assertEqual(compact["rows"][0]["pc"], 2)
        self.assertNotIn("limits", compact["rows"][0])
        self.assertEqual(compact["paths"][0]["scenarios"], normal["paths"][0]["scenarios"])
        self.assertEqual(compact["paths"][0]["length"], 5)
        self.assertNotIn("path", compact["paths"][0])
        self.assertLess(len(json.dumps(compact)), len(json.dumps(normal)))
        self.assertEqual(normal, self.s.dispatch(q))

    def test_generated_padding(self):
        def generated(*args, **kwargs):
            # The first part of "pair" is an actual NOP. Give it its own
            # generated ID to exercise diagnostics without an LLVM build.
            compiled = compile_kernel(*args, **kwargs)
            ids = list(compiled.ids)
            ids[ids.index("pair")] = "padding.0"
            compiled.ids = tuple(ids)
            compiled.padding = {"padding.0": "generated timing slot"}
            return compiled

        with patch("sassllvm.editor.compile_kernel", side_effect=generated):
            s = session()
            self.assertNotEqual(s.revision, self.s.revision)
            info = s.dispatch({"op": "inspect"})
            self.assertEqual(info["padding"][0]["pcs"], [2])
            self.assertEqual(info["instructions"][2]["pcs"], [3])
            result = s.dispatch({"op": "check", "ids": ["padding.0"]})
            slot, = result["rows"]
            self.assertEqual((slot["origin"], slot["flags"]), ("generated timing slot", 0))
            self.assertEqual(slot["opcode"], "NOP")
            batch = s.dispatch({"op": "apply", "base": s.revision, "edits": [
                {"op": "move", "id": "padding.0", "before": "pair"}]})
            self.assertEqual(batch["kind"], "invalid_edit")

    def test_invalid_page(self):
        revision = self.s.revision
        for op in ("check", "inspect"):
            for fields in [{"offset": True}, {"offset": -1}, {"limit": 0}, {"compact": 1},
                           {"around": "none"}, {"around": "a", "ids": []},
                           {"around": "a", "offset": 0}, {"ids": "a"}, {"ids": [1]}]:
                result = self.s.dispatch({"op": op, **fields})
                self.assertEqual(result["kind"], "invalid_edit")
                self.assertEqual(result["revision"], revision)


if __name__ == "__main__":
    unittest.main()
