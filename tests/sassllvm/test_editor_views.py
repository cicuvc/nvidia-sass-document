"""Local views use stable source IDs while keeping whole-function checks."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg
from tools.cubin_reader import ELFReader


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

    def test_fixed_per_thread_storage_is_part_of_the_revision(self):
        self.assertEqual(self.s.dispatch({"op": "inspect"})["private_bytes"], 0)
        with_stack = Session(replace(self.s.kernel, private_bytes=16))
        brief = with_stack.dispatch({"op": "inspect", "compact": True})
        self.assertEqual(brief["private_bytes"], 16)
        self.assertEqual(brief["allocation"]["frame_size"], 16)
        request = self.s.dispatch({"op": "patch", "checked": True})["patch"]
        self.assertEqual(with_stack.dispatch(request)["kind"], "stale_revision")

    def test_constant_image_size_and_patch_identity(self):
        self.assertEqual(self.s.dispatch({"op": "inspect"})["constant3_bytes"], 0)
        data = bytes.fromhex("00000000aacc5a5a0f00000000000000")
        k = replace(self.s.kernel, constant3=data.hex())
        s = Session(k)
        brief = s.dispatch({"op": "inspect", "compact": True, "ids": []})
        self.assertEqual(brief["constant3_bytes"], len(data))
        self.assertNotIn(data.hex(), json.dumps(brief))
        edits = [{"op": "min_stall", "id": "a", "cycles": 3}]
        self.assertTrue(s.dispatch({"op": "apply", "base": s.revision, "edits": edits})["ok"])
        self.assertEqual(ELFReader(s.compiled.cubin).section(".nv.constant3"), data)
        request = s.dispatch({"op": "patch", "checked": True})["patch"]
        replay = Session(k)
        self.assertTrue(replay.dispatch(request)["ok"])
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)
        changed = Session(replace(k, constant3=bytes(len(data)).hex()))
        self.assertEqual(changed.dispatch(request)["kind"], "stale_revision")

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

    def test_compact_candidate_and_focused_part(self):
        s = self.s
        q = {"op": "preview", "candidates": [[{"op": "select", "id": "pair", "choice": 1}],
                                             [{"op": "move", "id": "pair", "before": "a"}]],
             "focus": {"id": "pair", "part": 1}}
        detailed = s.dispatch(q)
        compact = s.dispatch(dict(q, compact=True))
        good, bad = compact["candidates"]
        self.assertEqual(bad, detailed["candidates"][1])
        self.assertEqual(good["target"]["part"], 1)
        self.assertIn("IADD3", good["target"]["sass"])
        self.assertIn("IADD ", good["target_before"]["sass"])
        self.assertNotIn("limits", good["target"])
        self.assertNotIn("bindings", good["changes"])
        self.assertEqual(good["changes"]["binding_count"], 0)
        self.assertNotIn("controls", good["changes"]["rows"][0]["after"])
        self.assertEqual(s.dispatch(q), detailed)
        applied = s.dispatch({"op": "apply", "base": s.revision, "edits": good["edits"],
                              "focus": q["focus"], "compact": True})
        self.assertEqual(applied, good)

    def test_focus_failures_and_generated_slots(self):
        s = self.s
        request = {"op": "apply", "base": s.revision, "edits": [
            {"op": "insert", "before": "pair", "id": "extra", "sass": "NOP"}]}
        for options in ({"focus": "typo"}, {"focus": {"id": "pair", "part": -1}},
                        {"focus": {"id": "pair", "part": True}}, {"focus": {"id": "pair", "part": 2}},
                        {"focus": None}, {"focus": {}}, {"compact": 1}):
            bad = s.dispatch(dict(request, **options))
            self.assertEqual(bad["kind"], "invalid_edit")
            self.assertEqual(request["base"], s.revision)
            self.assertNotIn("extra", s.compiled.ids)
        inserted = s.dispatch(dict(request, focus="extra", compact=True, ids=[]))
        self.assertTrue(inserted["ok"])
        self.assertIsNone(inserted["target_before"])
        self.assertEqual(inserted["target"]["id"], "extra")
        self.assertEqual(inserted["proof_count"], 1)
        self.assertEqual(inserted["delta"]["emitted_count"], 1)
        self.assertEqual(inserted["changes"]["rows"], [])
        result = s.dispatch({"op": "apply", "base": s.revision, "focus": "extra", "edits": [
            {"op": "restore", "id": "extra"}]})
        self.assertIsNone(result["target"])
        self.assertEqual(result["target_before"]["id"], "extra")
        self.assertEqual(result["revision"], request["base"])

    def test_generated_padding(self):
        regs = {"ptr": Reg("R", 2), "A": Reg("R", 4), "B": Reg("R", 2),
                "C": Reg("R", 4), "D": Reg("R", 4)}
        k = Kernel("timed", (), regs, (Block("entry", (
            Inst("mma", "HMMA.16816.F32.BF16 $0,$1,$2,$3", ("D",), ("A", "B", "C"),
                 effect="inline"),
            Inst("store", "STG.E.128 [$1],$0", uses=("D", "ptr"), effect="store"),
            Inst("exit", "EXIT", effect="branch"),
        )),))
        s = Session(k)
        info = s.dispatch({"op": "inspect"})
        pad, = info["padding"]
        self.assertEqual(pad["pcs"], [1])
        self.assertEqual(info["instructions"][1]["pcs"], [2])
        result = s.dispatch({"op": "check", "ids": [pad["id"]]})
        slot, = result["rows"]
        self.assertEqual((slot["origin"], slot["flags"]), (pad["origin"], 0))
        self.assertIn("HMMA", slot["origin"])
        self.assertEqual(slot["opcode"], "NOP")
        batch = s.dispatch({"op": "apply", "base": s.revision, "edits": [
            {"op": "move", "id": pad["id"], "before": "store"}]})
        self.assertEqual(batch["kind"], "invalid_edit")

    def test_part_after_partial_copy_elision(self):
        k = Kernel("pack", (), {"a": Reg(), "b": Reg(), "p": Reg("R", 2)}, (Block("entry", (
            Inst("a", "MOV32I $0, 1", ("a",)),
            Inst("b", "MOV32I $0, 2", ("b",)),
            Inst("pack", "MOV ${0:0},$1; MOV ${0:1},$2", ("p",), ("a", "b"), early=True,
                 word_copies=((0, 0, 0, 0), (0, 1, 1, 0))),
            Inst("use", "MOV RZ,$0", uses=("b",)),
            Inst("exit", "EXIT", effect="branch"),
        )),))
        s = Session(k, pins={"p": 0, "b": 3}, reuse=False)
        info = s.dispatch({"op": "inspect"})
        self.assertEqual(info["allocation"]["coalesced_words"], {"pack": [0]})
        self.assertEqual(info["instructions"][2]["parts"], [1])
        row, = s.dispatch({"op": "check", "ids": ["pack"]})["rows"]
        self.assertEqual(row["part"], 1)
        floor = {"op": "min_stall", "id": "pack", "cycles": 3}
        missing, remaining = s.dispatch({"op": "preview", "candidates": [
            [floor], [dict(floor, part=1)]]})["candidates"]
        self.assertEqual(missing["code"], "missing-site")
        self.assertEqual(remaining["control_overrides"], [dict(floor, part=1, pc=row["pc"], stall=3)])
        mark = {"op": "require_reuse", "id": "pack", "part": row["part"], "slots": ["Rb"]}
        result = s.dispatch({"op": "apply", "base": s.revision, "edits": [mark]})
        self.assertTrue(result["ok"], result.get("error"))
        changes = {d["part"]: d for d in result["changes"]["rows"] if d["id"] == "pack"}
        self.assertIsNone(changes[0]["before"])
        self.assertEqual(changes[1]["before"]["reads"], ["R3"])
        self.assertEqual(changes[1]["after"]["reads"], ["R3"])
        self.assertEqual(changes[1]["after"]["reuse"], ["Rb"])
        self.assertEqual(s.dispatch({"op": "inspect"})["instructions"][2]["parts"], [0, 1])

    def test_equal_copy_alias_is_not_a_hard_tie(self):
        k = Kernel("aliases", (), {v: Reg() for v in "abc"}, (Block("entry", (
            Inst("a", "MOV32I $0,1", ("a",)),
            Inst("b", "MOV $0,$1", ("b",), ("a",), copy=True),
            Inst("c", "IADD $0,PT,$1,$2", ("c",), ("a", "b")),
            Inst("ret", "EXIT", effect="branch"),
        )),))
        s = Session(k, max_regs=2, pins={"b": 0})
        joined = s.dispatch({"op": "apply", "base": s.revision, "edits": [
            {"op": "reserve", "file": "R", "words": [1]}]})
        self.assertTrue(joined["ok"], joined.get("error"))
        page = s.dispatch({"op": "inspect", "ids": ["a"]})
        self.assertEqual(page["allocation"]["copy_aliases"], {"b": "a"})
        live = s.dispatch({"op": "live", "id": "c"})
        self.assertEqual(live["before"]["pressure"]["R"], 1)
        self.assertEqual(live["before"]["virtual_words"]["R"], 2)
        self.assertEqual(live["regs"]["b"]["copy_alias"], "a")
        self.assertTrue(live["regs"]["b"]["pinned"])
        self.assertFalse(live["regs"]["a"]["pinned"])
        separate = s.dispatch({"op": "apply", "base": s.revision, "edits": [
            {"op": "release", "file": "R", "words": [1]}, {"op": "pin", "reg": "a", "base": 1}]})
        self.assertTrue(separate["ok"], separate.get("error"))
        self.assertEqual(separate["summary"]["allocation"]["copy_aliases"], {})
        self.assertIn("MOV R0,R1", s.compiled.sass)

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
