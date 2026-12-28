"""PHI save placement remains a transaction over the original selected order."""
from dataclasses import replace
import json
import unittest

from sassllvm.editor import Session
from sassllvm.model import Inst
from test_phi_split import apply, rotate


def choices():
    k = rotate()
    entry, loop, done = k.blocks
    gap = (Inst("gap1", "NOP"), Inst("gap2", "NOP"))
    items = loop.instructions
    return replace(k, blocks=(entry, replace(loop, instructions=items[:3] + gap + items[3:]), done))


AUTO = {"op": "options", "phi_split": True}
PLACE = {"op": "place_phi_save", "id": "old", "before": "next"}
RELEASE = {"op": "release_phi_save", "id": "old"}


class EditorPhiSplit(unittest.TestCase):
    def test_reversible_auto_and_physical_projection(self):
        k = rotate(2)
        s = Session(k)
        original = s.revision
        req = dict(op="preview", candidates=[[AUTO]])
        trial, = s.dispatch(req)["candidates"]
        self.assertEqual(s.revision, original)
        self.assertLess(trial["delta"]["emitted_count"], 0)
        edit = dict(op="apply", base=original, edits=[AUTO], expected_revision=trial["revision"])
        result = s.dispatch(edit)
        self.assertTrue(result["ok"], result)
        self.assertEqual(s.kernel, k)
        self.assertEqual(s.revision, trial["revision"])
        info = s.dispatch(dict(op="inspect", ids=["old"], compact=True))
        record, = info["allocation"]["phi_splits"]
        self.assertEqual(record["header"], "old")
        self.assertEqual(record["rewritten"], ["late", "storeprev"])
        save = record["save"]
        self.assertIn(save, info["allocation"]["bindings"])
        self.assertNotIn(save, info["regs"])
        view = s.dispatch(dict(op="check", ids=[save], compact=True))
        self.assertEqual(view["allocation"]["phi_splits"], [record])
        self.assertEqual([r["origin"] for r in view["rows"]], ["PHI_SAVE"]*2)
        self.assertEqual([r["pc"] for r in view["rows"]], record["pcs"])
        self.assertEqual(s.dispatch(dict(op="live", id="late"))["uses"], [save, save])
        self.assertEqual(s.dispatch(dict(op="live", id="late", stage="selected"))["uses"], ["cur", "cur"])
        self.assertEqual(s.dispatch(dict(op="live", id=save))["uses"], ["cur"])
        self.assertEqual(apply(s, dict(AUTO, phi_split=False))["revision"], original)
        self.assertFalse(s.compiled.allocation.phi_splits)

    def test_tune_manual_save_and_checked_replay(self):
        k = choices()
        s = Session(k)
        original = s.revision
        proposal = s.dispatch(dict(op="tune", id="storeprev", objective="stalls", limit=3))
        trials = proposal["candidates"]
        self.assertTrue(all(t["ok"] for t in trials))
        self.assertEqual({t["edits"][0]["before"] for t in trials}, {"gap1", "gap2", "next"})
        for trial in trials:
            self.assertEqual(trial["edits"][0]["id"], "old")
        self.assertEqual(s.revision, original)
        self.assertTrue(apply(s, dict(PLACE, before="gap1"))["ok"])
        self.assertEqual(s.dispatch({"op": "inspect"})["phi_saves"], {"old": "gap1"})
        self.assertTrue(apply(s, AUTO)["ok"])
        split, = s.compiled.allocation.phi_splits
        self.assertEqual(split.before, "gap1")
        self.assertEqual(s.compiled.ids.index("gap1"), s.compiled.ids.index(split.save) + 1)
        patch = json.loads(json.dumps(s.dispatch(dict(op="patch", checked=True))["patch"]))
        other = Session(k)
        result = other.dispatch(patch)
        self.assertTrue(result["ok"], result)
        self.assertEqual(other.revision, s.revision)
        self.assertEqual(other.compiled.cubin, s.compiled.cubin)
        self.assertEqual(apply(s, RELEASE, dict(AUTO, phi_split=False))["revision"], original)

    def test_locks_and_operand_overrides(self):
        k = rotate()
        for site in ("old", "past", "next", "late", "storecur", "storeprev"):
            with self.subTest(site=site):
                s = Session(k, phi_split=True)
                original = s.revision
                self.assertTrue(apply(s, dict(op="lock", id=site))["ok"])
                self.assertFalse(s.compiled.allocation.phi_splits)
                self.assertEqual(apply(s, dict(op="unlock", id=site))["revision"], original)
        s = Session(k, phi_split=True)
        result = apply(s, dict(op="bind_operand", id="late", role="use", index=0, base=12))
        self.assertTrue(result["ok"], result)
        self.assertFalse(s.compiled.allocation.phi_splits)
        self.assertEqual(result["operand_bindings"][0]["base"], 12)

    def test_invalid_edits_are_atomic(self):
        s = Session(rotate())
        self.assertTrue(apply(s, PLACE)["ok"])
        original = s.revision
        for edit in (dict(AUTO, phi_split=1), dict(PLACE, before=["next"]), dict(PLACE, before="late"),
                     dict(PLACE, id="past"), dict(PLACE, before="sum"), dict(RELEASE, id="past"),
                     dict(op="lock", id="old"), dict(op="pin", reg="cur", base=8)):
            with self.subTest(edit=edit):
                self.assertFalse(apply(s, edit)["ok"])
                self.assertEqual(s.revision, original)
        # A batch can release a placement and lock its old anchor together.
        self.assertTrue(apply(s, dict(op="lock", id="next"), RELEASE)["ok"])
        self.assertFalse(s.compiled.allocation.phi_splits)

    def test_explicit_stall_retains_a_transfer_until_release(self):
        s = Session(rotate())
        floor = dict(op="min_stall", id="old", cycles=5)
        self.assertTrue(apply(s, floor)["ok"])
        self.assertTrue(apply(s, AUTO)["ok"])
        self.assertFalse(s.compiled.allocation.phi_splits)
        pc = s.compiled.ids.index("old")
        self.assertGreaterEqual(s.compiled.machine.instructions[pc].controls["stall"], 5)
        self.assertTrue(apply(s, dict(op="release_stall", id="old"))["ok"])
        self.assertTrue(s.compiled.allocation.phi_splits)
        patch = s.dispatch(dict(op="patch", checked=True))["patch"]
        fresh = Session(rotate())
        self.assertEqual(fresh.dispatch(patch)["revision"], s.revision)
