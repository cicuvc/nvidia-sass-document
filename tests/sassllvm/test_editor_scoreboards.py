"""A physical scoreboard policy can change independently of forwarding and reuse."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from experiments.sm120_schedule import packed
from experiments.sm120_schedule.scoreboard_edit import short_case
from sassllvm import compile_ir, select_ir
from sassllvm.editor import Session
from test_editor import add_kernel, apply
from test_editor_controls import floor, replay


def policy(name):
    return {"op": "scoreboards", "policy": name}


class Scoreboards(unittest.TestCase):
    def test_restore_and_retime(self):
        for mode, default, other in (("tuned", "grouped", "conservative"),
                                     ("default", "conservative", "grouped")):
            original = Session(add_kernel(), schedule_mode=mode)
            s = Session(add_kernel(), schedule_mode=mode, scoreboards=default)
            self.assertEqual(s.revision, original.revision)
            changed = apply(s, policy(other))
            self.assertEqual(changed["summary"]["scoreboards"], other)
            # No variable-latency claims here. Later edits can add claims,
            # so even a policy change with identical bytes gets a new ID.
            self.assertEqual(s.compiled.cubin, original.compiled.cubin)
            self.assertNotEqual(s.revision, original.revision)
            self.assertEqual(s.revision, Session(add_kernel(), schedule_mode=mode,
                                                 scoreboards=other).revision)
            apply(s, floor("a", 5))
            result = apply(s, policy(default))
            self.assertEqual(result["control_overrides"][0]["stall"], 5)
            self.assertEqual(s.compiled.machine.cfg_scoreboards, default)
            replay(s, Session(add_kernel(), schedule_mode=mode))
            apply(s, {"op": "release_stall", "id": "a"})
            self.assertEqual(s.revision, original.revision)

    def test_validation_and_rollback(self):
        s = Session(add_kernel())
        rev = s.revision
        for bad in (None, False, 1, {}, [], "unknown"):
            failed = apply(s, policy("grouped"), policy(bad))
            self.assertEqual(failed["kind"], "invalid_edit")
            self.assertEqual(s.revision, rev)
            if bad is not None:
                with self.assertRaisesRegex(ValueError, "scoreboard policy"):
                    Session(add_kernel(), scoreboards=bad)
        self.assertEqual(apply(s, {"op": "scoreboards"})["kind"], "invalid_edit")
        self.assertEqual(s.dispatch({"op": "patch"})["patch"]["edits"], [])


class LoadGroups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = packed.source("short_mix")
        cls.kernel = select_ir(cls.text)
        cls.options = {"schedule_mode": "tuned", "order_strategy": "default"}

    def test_preview_and_replay(self):
        s = Session(self.kernel, **self.options)
        original, old_image = s.revision, s.compiled
        edits = [[policy("conservative")], [policy("bounded")]]
        report = s.dispatch({"op": "preview", "candidates": edits,
                             "scenarios": {"short": {"*": 12}}})
        self.assertEqual(report["baseline"]["scoreboards"], "grouped")
        one, two = report["candidates"]
        self.assertEqual([t["summary"]["scoreboards"] for t in (one, two)],
                         ["conservative", "bounded"])
        self.assertNotEqual(one["revision"], two["revision"])
        self.assertIs(s.compiled, old_image)
        self.assertEqual(one["changes"]["bindings"], {})
        self.assertTrue(one["changes"]["rows"])
        stale = s.dispatch({"op": "apply", "base": original, "edits": edits[0],
                            "expected_revision": two["revision"]})
        self.assertEqual(stale["kind"], "target_mismatch")
        self.assertEqual(s.revision, original)
        accepted = s.dispatch({"op": "apply", "base": original, "edits": edits[0],
                               "expected_revision": one["revision"]})
        self.assertTrue(accepted["ok"], accepted)
        self.assertEqual(s.compiled.latency_profile, old_image.latency_profile)
        self.assertNotEqual(s.compiled.cubin, old_image.cubin)
        for op in ("inspect", "check"):
            self.assertEqual(s.dispatch({"op": op, "compact": True})["scoreboards"], "conservative")
        direct = compile_ir(self.text, scoreboards="conservative", **self.options)
        self.assertEqual(s.compiled.cubin, direct.cubin)
        replay(s, Session(self.kernel, **self.options))
        self.assertTrue(apply(s, policy("grouped"))["ok"])
        self.assertEqual(s.revision, original)

    def test_cli(self):
        cmd = [sys.executable, "-m", "sassllvm", "-", "--schedule", "tuned",
               "--scoreboards", "conservative", "--emit", "check"]
        result = json.loads(subprocess.check_output(cmd, input=self.text.encode(),
                                                   cwd=Path(__file__).resolve().parents[2]))
        self.assertEqual(result["scoreboards"], "conservative")
        self.assertEqual(result["schedule_mode"], "tuned")

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_independent_wait_layouts(self):
        s = Session(self.kernel, **self.options, allow_execution="gpu")
        before = s.revision
        case = short_case(17, 126)
        for value in ("conservative", "bounded"):
            result = s.dispatch({"op": "validate", "base": before, "cases": [case],
                                 "edits": [policy(value)]})
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["cases"][0]["buffers"]["out"]["candidate_expected"])
            self.assertEqual(s.revision, before)
