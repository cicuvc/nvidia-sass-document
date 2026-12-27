"""Checked replay and rejection of ambiguous JSON before execution or commit."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_json import loads
from sassllvm.editor_optimize import optimize
from test_editor import add_kernel
from test_editor_regions import arithmetic


class Replay(unittest.TestCase):
    def test_checked_and_legacy_patches(self):
        s = Session(add_kernel())
        a = dict(op="select", id="add", choice=1)
        b = dict(op="move", id="out", before="add")
        initial = s.revision
        for edit in (a, b):
            trial, = s.dispatch(dict(op="preview", candidates=[[edit]]))["candidates"]
            expected = trial["revision"]
            accepted = s.dispatch(dict(op="apply", base=s.revision, edits=[edit], expected_revision=expected))
            self.assertEqual(accepted["revision"], expected)
            self.assertTrue(accepted["ok"])
        legacy = s.dispatch(dict(op="patch"))["patch"]
        self.assertEqual(legacy, dict(op="apply", base=initial, edits=[a, b]))
        checked = s.dispatch(dict(op="patch", checked=True))["patch"]
        self.assertEqual(checked, dict(legacy, expected_revision=s.revision))
        self.assertEqual(s.dispatch(dict(op="patch", checked=1))["kind"], "invalid_edit")
        for request in (legacy, checked):
            fresh = Session(add_kernel())
            response = fresh.dispatch(loads(json.dumps(request)))
            self.assertEqual(response["revision"], s.revision)
            self.assertEqual(fresh.compiled.cubin, s.compiled.cubin)

    def test_target_mismatch_does_not_commit_or_run(self):
        s = Session(add_kernel(), allow_execution="gpu")
        initial, image = s.revision, s.compiled.cubin
        edits = [dict(op="select", id="add", choice=1)]
        expected = s.dispatch(dict(op="preview", candidates=[edits]))["candidates"][0]["revision"]
        case = dict(args=[{"buffer": "out"}], block=[1], buffers={"out": {"size": 4}})
        req = dict(op="apply", base=initial, expected_revision=initial, edits=edits)
        with patch("sassllvm.editor_validation.Executor.run", side_effect=AssertionError("executed")), \
                patch("sassllvm.editor.compile_kernel", side_effect=AssertionError("uncached")):
            for request in (req, dict(req, op="validate", cases=[case])):
                failed = s.dispatch(request)
                self.assertEqual(failed["kind"], "target_mismatch")
                self.assertEqual(failed["revision"], initial)
                self.assertEqual(failed["candidate_revision"], expected)
                self.assertEqual(failed["expected_revision"], initial)
        for target in ([], 0, None, True, "", "wrong", "g" * 64):
            self.assertEqual(s.dispatch(dict(req, expected_revision=target))["kind"], "invalid_edit")
        self.assertEqual(s.revision, initial)
        self.assertEqual(s.compiled.cubin, image)
        self.assertEqual(s.dispatch(dict(op="patch"))["patch"]["edits"], [])
        accepted = s.dispatch(dict(req, expected_revision=expected))
        self.assertEqual(accepted["revision"], expected)
        stale = s.dispatch(req)
        self.assertEqual(stale["kind"], "stale_revision")

    def test_client_checks_the_actual_edited_candidate(self):
        s = Session(arithmetic())
        initial = s.revision

        def alter(request):
            if request["op"] == "apply":
                request["edits"] = []
            return s.dispatch(request)

        with self.assertRaisesRegex(ValueError, "target_mismatch"):
            optimize(alter, objective="size", budget=8)
        self.assertEqual(s.revision, initial)

    def test_duplicate_or_nonfinite_json(self):
        for bad in ('{"op":"check","op":"patch"}', r'{"id":3,"i\u0064":"other"}',
                    '[NaN]', '[Infinity]', '[-Infinity]', '[1e999]', '[' * 65 + ']' * 65,
                    '[' * 3000 + ']' * 3000):
            with self.assertRaises(ValueError):
                loads(bad)
        self.assertEqual(loads('[1e2,{"nested":1},{"nested":2}]'), [100, {"nested": 1}, {"nested": 2}])

    @unittest.skipUnless(getattr(sys, "get_int_max_str_digits", lambda: 0)(), "no decimal digit limit")
    def test_clock_overflow_detected_before_commit(self):
        s = Session(add_kernel())
        original = s.revision
        edits = [dict(op="select", id="add", choice=1)]
        huge = 10 ** sys.get_int_max_str_digits() - 1
        req = dict(op="apply", base=original, edits=edits, scenarios={"huge": {"*": huge}})
        result = s.dispatch(loads(json.dumps(req)))
        self.assertEqual(result["kind"], "scenario")
        self.assertEqual(s.revision, original)
        self.assertTrue(s.dispatch(dict(op="check"))["ok"])


def cli(*args, data="", seed=10, module="sassllvm"):
    return subprocess.run([sys.executable, "-m", module, *args], cwd=ROOT, capture_output=True, text=True,
                          env=dict(os.environ, PYTHONHASHSEED=str(seed)), input=data)


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class CLI(unittest.TestCase):
    def test_recovery_replay_and_output_preservation(self):
        src = ROOT / "llvm-sass/examples/vadd.ll"
        s = Session(select_ir(src.read_bytes()), order_strategy="default")
        mad = next(i for i in s.kernel.instructions if i.origin == "IMAD")
        edit = dict(op="select", id=mad.id, choice=1)
        req = dict(op="apply", base=s.revision, edits=[edit])
        lines = [json.dumps(req).replace('"choice": 1', '"choice":0, "choice":1'),
                 '{"op":"check","ids":[NaN]}', '[' * 1500 + ']' * 1500, '{"op":"patch"}',
                 json.dumps(req), '{"op":"patch","checked":true}']
        with TemporaryDirectory() as tmp:
            output, patchfile = Path(tmp, "out.sass"), Path(tmp, "patch.json")
            proc = cli(src, "--interactive", "--emit", "patch", "-o", patchfile, data="\n".join(lines))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            *errors, empty, accepted, saved = [loads(text) for text in proc.stdout.splitlines()]
            self.assertEqual([r["kind"] for r in errors], ["json"] * 3)
            self.assertEqual(empty["patch"]["edits"], [])
            self.assertEqual(saved["patch"]["expected_revision"], accepted["revision"])
            self.assertEqual(loads(patchfile.read_text()), saved["patch"])
            self.assertTrue(s.dispatch(saved["patch"])["ok"])
            replay = cli(src, "--patch", patchfile, "-o", output, seed=77)
            self.assertEqual(replay.returncode, 0, replay.stderr)
            self.assertEqual(output.read_text(), s.compiled.sass)
            saved["patch"]["edits"] = []
            for text, message in ((json.dumps(saved["patch"]), "expected candidate revision"),
                                  (lines[0], "duplicate JSON key")):
                patchfile.write_text(text)
                failed = cli(src, "--patch", patchfile, "-o", output, seed=11)
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn(message, failed.stderr)
                self.assertEqual(output.read_text(), s.compiled.sass)

    def test_search_rejects_ambiguous_parameters(self):
        for option, value, diagnostic in (("--latencies", '{"LDG":6,"LDG":90}', "duplicate JSON key"),
                                          ("--pattern", "null", "JSON list"),
                                          ("--timing", '{"seed":1e999}', "non-finite")):
            p = cli(option, value, "--", "absent.ll", module="sassllvm.editor_optimize")
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(diagnostic, p.stderr)


if __name__ == "__main__":
    unittest.main()
