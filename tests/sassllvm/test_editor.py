"""Agent transactions at the selected instruction boundary. No GPU needed."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg


def add_kernel(value=5):
    return Kernel(
        "add_kernel", (("out", 8),),
        {"ptr": Reg("R", 2), "a": Reg(), "b": Reg(), "s": Reg()},
        (Block("entry", (
            Inst("a", f"MOV32I $0,{value}", ("a",)),
            Inst("b", "MOV32I $0,7", ("b",)),
            Inst("add", "IADD $0,PT,$1,$2", ("s",), ("a", "b"),
                 alternatives=("IADD3 $0,$1,$2,RZ",)),
            Inst("out", "LDC.64 $0,#param(out)", ("ptr",)),
            Inst("st", "STG.E [$0],$1", (), ("ptr", "s"), "store"),
            Inst("ret", "EXIT", effect="branch"),
        )),))


def ffma_kernel():
    return Kernel(
        "ffma", (), {v: Reg() for v in "abcxy"},
        (Block("entry", (
            Inst("a", "MOV32I $0,1", ("a",)),
            Inst("b", "MOV32I $0,2", ("b",)),
            Inst("c", "MOV32I $0,3", ("c",)),
            Inst("x", "FFMA $0,$1,$2,$3", ("x",), ("a", "b", "c")),
            Inst("y", "FFMA $0,$1,$2,$3", ("y",), ("a", "b", "c")),
            Inst("ret", "EXIT", effect="branch"),
        )),))


def apply(session, *edits):
    return session.dispatch({"op": "apply", "base": session.revision, "edits": list(edits)})


class Editor(unittest.TestCase):
    def setUp(self):
        self.s = Session(add_kernel())

    def test_inspect_check(self):
        s = self.s
        data = json.loads(json.dumps(s.dispatch({"op": "inspect"})))
        self.assertEqual(data["instructions"][2]["id"], "add")
        self.assertEqual(data["instructions"][2]["choices"][1], "IADD3 $0,$1,$2,RZ")
        self.assertEqual(data["regs"]["ptr"]["width"], 2)
        check = s.dispatch({"op": "check", "scenarios": {"toy": {"*": 8}}})
        self.assertTrue(check["verified"])
        self.assertEqual(check["revision"], data["revision"])
        self.assertIn("IADD ", check["rows"][2]["sass"])
        self.assertEqual(check["rows"][2]["id"], "add")
        self.assertGreater(check["paths"][0]["scenarios"]["toy"]["cycles"], 8)
        json.dumps(check, allow_nan=False)

    def test_preview_apply_and_stale_revision(self):
        s = self.s
        revision, cubin = s.revision, s.compiled.cubin
        edits = [{"op": "move", "id": "out", "before": "add"},
                 {"op": "select", "id": "add", "choice": 1},
                 {"op": "pin", "reg": "ptr", "base": 12}]
        rejected = [{"op": "move", "id": "add", "before": "a"}]
        preview = s.dispatch({"op": "preview", "base": revision, "candidates": [edits, rejected]})
        self.assertTrue(preview["ok"], preview)
        one, two = preview["candidates"]
        self.assertTrue(one["ok"], one)
        self.assertEqual(two["kind"], "order")
        self.assertEqual(two["edge"]["value"], "a")
        self.assertEqual(s.revision, revision)
        self.assertEqual(s.compiled.cubin, cubin)
        result = apply(s, *edits)
        self.assertEqual(result, one)
        self.assertIn("LDC.64 {R12,R13}", s.compiled.sass)
        self.assertIn("IADD3 ", s.compiled.sass)
        self.assertEqual(result["changes"]["bindings"]["ptr"]["after"], 12)
        self.assertNotEqual(revision, result["revision"])
        self.assertNotEqual(s.compiled.cubin, cubin)
        stale = s.dispatch({"op": "apply", "base": revision, "edits": edits})
        self.assertEqual(stale["kind"], "stale_revision")
        self.assertEqual(stale["revision"], result["revision"])

    def test_group_move_only_validates_final_order(self):
        s = self.s
        result = apply(s, {"op": "move", "id": "a", "after": "add"},
                       {"op": "move", "id": "add", "after": "a"})
        self.assertTrue(result["ok"], result)
        self.assertEqual([i.id for i in s.kernel.instructions][:3], ["b", "a", "add"])

    def test_rollback_and_live_conflict(self):
        s, rev = self.s, self.s.revision
        failed = apply(s, {"op": "select", "id": "add", "choice": 1},
                       {"op": "pin", "reg": "a", "base": 0},
                       {"op": "pin", "reg": "b", "base": 0})
        self.assertEqual(failed["kind"], "live_conflict")
        self.assertEqual(set(failed["values"]), {"a", "b"})
        self.assertEqual(s.revision, rev)
        self.assertEqual(s.pins, {})
        self.assertNotIn("IADD3", s.compiled.sass)
        align = apply(s, {"op": "pin", "reg": "ptr", "base": 7})
        self.assertEqual(align["kind"], "allocation")
        self.assertEqual(s.dispatch({"op": "patch"})["patch"]["edits"], [])

    def test_locked_bindings_and_order(self):
        s = Session(add_kernel(), pins={"ptr": 6}, reserved={"R": (4, 5)})
        self.assertTrue(apply(s, {"op": "lock", "id": "add"},
                             {"op": "reserve", "file": "R", "words": [0, 1]})["ok"])
        rev = s.revision
        for edit in [{"op": "move", "id": "out", "before": "a"},
                     {"op": "select", "id": "add", "choice": 1},
                     {"op": "move", "id": "add", "before": "out"},
                     {"op": "unpin", "reg": "ptr"},
                     {"op": "release", "file": "R", "words": [4]},
                     {"op": "pin", "reg": "ptr", "base": 10}]:
            self.assertFalse(apply(s, edit)["ok"], edit)
            self.assertEqual(s.revision, rev)
        self.assertTrue(apply(s, {"op": "order"})["ok"])
        self.assertEqual(s.kernel.instructions[2].id, "add")
        self.assertTrue(apply(s, {"op": "unlock", "id": "add"},
                             {"op": "release", "file": "R", "words": [0, 1]},
                             {"op": "pin", "reg": "a", "base": 1})["ok"])
        self.assertTrue(apply(s, {"op": "unpin", "reg": "a"})["ok"])
        self.assertEqual(s.pins, {"ptr": 6})
        self.assertEqual(s.reserved, {"R": (4, 5)})

    def test_patch_is_portable_and_rejects_changed_source(self):
        s = self.s
        self.assertTrue(apply(s, {"op": "move", "id": "out", "before": "a"},
                             {"op": "lock", "id": "out"})["ok"])
        self.assertTrue(apply(s, {"op": "select", "id": "add", "choice": 1})["ok"])
        patch = s.dispatch({"op": "patch"})["patch"]
        fresh = Session(add_kernel())
        replay = fresh.dispatch(json.loads(json.dumps(patch)))
        self.assertEqual(replay["revision"], s.revision)
        self.assertEqual(fresh.compiled.cubin, s.compiled.cubin)
        changed = Session(add_kernel(value=6))
        self.assertEqual(changed.dispatch(patch)["kind"], "stale_revision")
        patch["edits"].clear()
        self.assertEqual(len(s.dispatch({"op": "patch"})["patch"]["edits"]), 3)

    def test_fill_filters_semantic_dependences(self):
        s, rev = self.s, self.s.revision
        fill = s.dispatch({"op": "fill", "before": "add"})
        self.assertEqual(fill["target"]["id"], "add")
        self.assertEqual(fill["available"], 1)
        one, = fill["candidates"]
        self.assertTrue(one["ok"], one)
        self.assertEqual(one["edits"], [{"op": "move", "id": "out", "before": "add"}])
        self.assertEqual(one["target"]["id"], "add")
        self.assertLess(one["target"]["idle_before"], fill["target"]["idle_before"])
        self.assertEqual(s.revision, rev)

    def test_reuse_option_and_rows(self):
        s = Session(ffma_kernel(), reuse=False)
        result = apply(s, {"op": "options", "reuse": True})
        self.assertTrue(result["ok"], result)
        self.assertGreater(result["delta"]["reuse_marks"], 0)
        self.assertLess(result["delta"]["banks"]["hot_conflicts"], 0)
        x = next(c for c in result["changes"]["rows"] if c["id"] == "x")
        self.assertEqual(x["before"]["reuse"], [])
        self.assertEqual(x["after"]["reuse"], ["Ra", "Rb", "Rc"])

    def test_tune_previews_reproducible_edits(self):
        s = Session(ffma_kernel(), bank_aware=False, reuse=False)
        before = s.revision
        result = s.dispatch({"op": "tune", "id": "x"})
        self.assertEqual(result["target"]["id"], "x")
        self.assertEqual(before, s.revision)
        best = result["candidates"][0]
        self.assertTrue(best["ok"], best)
        self.assertLess(best["delta"]["banks"]["hot_conflicts"], 0)
        self.assertTrue(any(c["edits"][0]["op"] == "pin" for c in result["candidates"]))
        self.assertEqual(apply(s, *best["edits"])["revision"], best["revision"])
        self.assertTrue(s.dispatch({"op": "inspect"})["options"]["bank_aware"])

    def test_schedule_mode_is_part_of_the_baseline(self):
        k = Kernel("chain", (), {v: Reg() for v in "abx"}, (Block("entry", (
            Inst("pair", "IADD $0,PT,$1,$2; IMAD $0,$0,7,$2", ("x",), ("a", "b"),
                 effect="inline", early=True),
            Inst("exit", "EXIT", effect="branch"),
        )),))
        default, tuned = Session(k), Session(k, schedule_mode="tuned")
        self.assertNotEqual(default.revision, tuned.revision)
        self.assertEqual(tuned.dispatch({"op": "inspect"})["schedule_mode"], "tuned")
        result = tuned.dispatch({"op": "check"})
        self.assertTrue(result["verified"])
        self.assertEqual(result["rows"][1]["distance"], 5)
        self.assertIn("iadd-to-imad-ra", result["rows"][1]["limits"][0]["rule"])
        self.assertFalse(apply(tuned, {"op": "options", "schedule_mode": "default"})["ok"])
        self.assertEqual(tuned.dispatch(default.dispatch({"op": "patch"})["patch"])["kind"],
                         "stale_revision")

    def test_invalid_requests(self):
        s, rev = self.s, self.s.revision
        for command in [None, [], {}, {"op": "check", "unknown": False}, {"op": "bogus"},
                        {"op": "apply", "edits": []}, {"op": "preview", "candidates": {}},
                        {"op": "fill", "before": "bad"}, {"op": "fill", "before": "a", "limit": -1}]:
            self.assertFalse(s.dispatch(command)["ok"], command)
        for edit in [{"op": "move", "id": "a", "after": "s", "before": "t"},
                     {"op": "move", "id": "a", "before": "a"},
                     {"op": "pin", "reg": "b", "base": False},
                     {"op": "select", "id": "add", "choice": -1},
                     {"op": "select", "id": "bad", "choice": 0},
                     {"op": "lock", "id": "a", "before": "b"},
                     {"op": "options", "reuse": "false"}, {"op": "rewrite"}]:
            self.assertFalse(apply(s, edit)["ok"], edit)
        self.assertEqual(s.revision, rev)


if __name__ == "__main__":
    unittest.main()
