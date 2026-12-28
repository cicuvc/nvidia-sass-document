"""Read-bank estimates compare exactly the same emitted operations."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg
from test_allocation_bank_timing import collector_stream
from test_editor import add_kernel


def free_window():
    ffma = "FFMA RZ,$0,$1,$2"
    body = tuple(Inst(f"f{i}", ffma, uses=("a" if i % 2 else "d", "b", "c"),
                      alternatives=(ffma + "; " + ffma,)) for i in range(5))
    k = Kernel("roles", (), {v: Reg() for v in "abcd"}, (Block("entry", (
        *body, Inst("exit", "EXIT", effect="branch"),
    )),))
    return Session(k, pins={"a": 0, "b": 4, "c": 1}, reuse=False, bank_aware=False)


class ReadOverlap(unittest.TestCase):
    def test_local_assessment_and_checked_application(self):
        k, pins = collector_stream(64)
        opts = dict(pins=pins, reuse=False, bank_aware=False)
        s = Session(k, **opts)
        original = s.revision, s.compiled.cubin
        query = dict(op="read_overlap", first=dict(id="body", part=1), last=dict(id="body", part=63),
                     candidates=[[dict(op="pin", reg="c", base=3)], [dict(op="options", reuse=True)]])
        result = s.dispatch(query)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["scope"], "window")
        self.assertIn("ready", result["assumptions"][0])
        base = result["baseline"]
        self.assertEqual((base["count"], base["cycles"], base["serial_cycles"]), (63, 126, 126))
        good, marked = result["candidates"]
        self.assertEqual(good["window"]["cycles"], 95)
        self.assertEqual(good["delta"]["cycles"], -31)
        self.assertEqual(good["delta"]["serial_cycles"], 0)
        self.assertEqual(good["window"]["rows"][0]["slots"], "EEO")
        self.assertEqual(good["window"]["rows"][1]["slots"], "OEO")
        self.assertEqual(good["window"]["rows"][-1]["cycles"], 95)
        self.assertEqual((marked["kind"], marked["code"]), ("read_overlap", "unsupported"))
        self.assertIn("reuse", marked["detail"])
        self.assertEqual((marked["id"], marked["part"]), ("body", 1))
        self.assertEqual((s.revision, s.compiled.cubin), original)
        with patch("sassllvm.editor.compile_kernel", side_effect=AssertionError("uncached candidate")):
            applied = s.dispatch(dict(op="apply", base=good["base"], edits=good["edits"],
                                      expected_revision=good["revision"]))
        self.assertEqual(applied["revision"], good["revision"])
        self.assertEqual(applied["changes"]["bindings"]["c"], {"before": 2, "after": 3})
        replay = Session(k, **opts)
        self.assertTrue(replay.dispatch(s.dispatch(dict(op="patch", checked=True))["patch"])["ok"])
        self.assertEqual(s.compiled.cubin, replay.compiled.cubin)

    def test_changes_outside_the_window_and_reordering(self):
        s = free_window()
        result = s.dispatch(dict(op="read_overlap", first="f0", last="f3", candidates=[
            [dict(op="move", id="f3", before="f0")],
            [dict(op="insert", id="pad", before="f0", sass="NOP")],
            [dict(op="move", id="f4", before="f1")],
            [dict(op="select", id="f3", choice=1)],
            [dict(op="min_stall", id="f2", cycles=4)],
            [dict(op="pin", reg="d", base=1)],
        ]))
        reordered, shifted, crossed, expanded, stalled, conflict = result["candidates"]
        self.assertEqual([r["id"] for r in reordered["window"]["rows"]], ["f3", "f0", "f1", "f2"])
        self.assertEqual(shifted["window"]["first_pc"], 1)
        self.assertEqual(shifted["window"]["last_pc"], 4)
        self.assertEqual(shifted["delta"]["cycles"], 0)
        self.assertEqual((crossed["code"], crossed["id"]), ("changed-scope", "f4"))
        self.assertEqual((expanded["code"], expanded["id"]), ("changed-scope", "f3"))
        self.assertEqual((stalled["code"], stalled["id"]), ("unsupported", "f2"))
        self.assertIn("stall", stalled["detail"])
        self.assertEqual(conflict["kind"], "live_conflict")

    def test_compact_and_errors_do_not_mutate(self):
        s = free_window()
        rev = s.revision
        q = dict(op="read_overlap", first="f0", last="f2", compact=True, candidates=[[]])
        result = s.dispatch(q)
        candidate, = result["candidates"]
        self.assertNotIn("rows", result["baseline"])
        self.assertEqual(candidate["window"], result["baseline"])
        self.assertEqual(candidate["revision"], rev)
        self.assertEqual(s.dispatch(dict(q, last="f0"))["baseline"]["count"], 1)
        self.assertEqual(s.dispatch(dict(q, first="f3"))["code"], "order")
        self.assertEqual(s.dispatch(dict(q, first={"id": "f0", "part": 1}))["code"], "missing-site")
        self.assertEqual(s.dispatch(dict(q, base="changed"))["kind"], "stale_revision")
        for invalid in (dict(compact=0), dict(first=1), dict(first={"id": "f0", "part": True}),
                        dict(last={"id": "f0"}), dict(candidates={}), dict(last={"part": 0, "id": []})):
            self.assertEqual(s.dispatch(dict(q, **invalid))["kind"], "invalid_edit")
        self.assertEqual(s.revision, rev)
        invalid = Session(add_kernel()).dispatch(dict(op="read_overlap", first="a", last="b"))
        self.assertEqual((invalid["kind"], invalid["id"]), ("read_overlap", "a"))
        self.assertIn("FFMA", invalid["error"])

    @unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
    def test_inline_operands_from_llvm(self):
        body = "FFMA RZ,$0,$2,$1; FFMA RZ,$3,$2,$1; " * 8
        source = """
        define void @probe(i32 %a, i32 %b, i32 %c, i32 %d) {
          call void asm sideeffect "IADD3 RZ,$0,$1,$2; MOV RZ,$3; BODY",
              "r,r,r,r"(i32 %a, i32 %b, i32 %c, i32 %d)
          ret void
        }"""
        k = select_ir(source.replace("BODY", body))
        inst = next(i for i in k.instructions if i.effect == "inline")
        a, b, c, d = inst.uses
        s = Session(k, pins={a: 0, b: 1, c: 4}, reuse=False, bank_aware=False)
        result = s.dispatch(dict(op="read_overlap", first=dict(id=inst.id, part=2),
                                 last=dict(id=inst.id, part=17), compact=True,
                                 candidates=[[dict(op="pin", reg=d, base=3)]]))
        self.assertEqual(result["baseline"]["cycles"], 32)
        trial, = result["candidates"]
        self.assertEqual(trial["window"]["cycles"], 24)
        self.assertEqual(trial["window"]["serial_cycles"], 32)


if __name__ == "__main__":
    unittest.main()
