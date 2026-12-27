"""Search through the JSON protocol, validate trusted variants and replay cubins."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_optimize import optimize
from sassllvm.editor_validation import ValidationError, find_semu
from test_editor_fill import spaced_load
from test_editor_orders import guarded_load
from test_editor_regions import SOURCE, arithmetic, vector


class Search(unittest.TestCase):
    def test_timing_checks_before_execution(self):
        for backend, cases, options in ((None, [{}], {}), ("semu", [{}], {}), ("gpu", None, {}),
                                       ("gpu", [{}], {"pairs": 0})):
            session = Session(arithmetic(), allow_execution=backend)

            def dispatch(query):
                self.assertNotIn(query["op"], ("validate", "apply"))
                return session.dispatch(query)

            with self.assertRaisesRegex(ValueError, "timing"):
                optimize(dispatch, cases=cases, timing=options)

    def test_search_targets_the_limiting_scoreboard_producer(self):
        s = Session(spaced_load())
        requests = []

        def send(message):
            requests.append(message)
            return s.dispatch(message)

        optimize(send, objective="cycles", rounds=1, latencies={"*": 8, "LDG": 80})
        self.assertEqual([r["id"] for r in requests if r["op"] == "hoist"], ["ld"])

    def test_ranked_scores_and_failures(self):
        s = Session(guarded_load())
        choices = [[{"op": "move", "id": "ld", "after": "user"}], [],
                   [{"op": "move", "id": "other", "before": "user"}]]
        for objective in ("size", "pressure", "banks", "stalls", "cycles"):
            options = {}
            if objective == "cycles":
                options.update(path=1, scenario="read", scenarios={"read": {"LDG": 80, "*": 12}})
            if objective == "pressure":
                options["pressure_file"] = "P"
            q = s.dispatch(dict(op="preview", objective=objective, candidates=choices,
                                compact=True, ids=[], **options))
            scores, fields = q["candidate_scores"], q["score_fields"]
            self.assertEqual(len(fields), len(q["baseline_score"]))
            self.assertEqual(len(set(fields)), len(fields))
            self.assertIsNone(scores[-1])
            self.assertEqual(scores[:-1], sorted(scores[:-1]))
            before = next(i for i, c in enumerate(q["candidates"]) if not c["edits"])
            self.assertEqual(scores[before], q["baseline_score"])
            if objective == "cycles":
                self.assertEqual(q["candidate_cycles"], [s[0] if s else None for s in scores])
            if objective == "pressure":
                self.assertIn("allocation.pressure.P", fields)

    def test_json_only_client_bounded_search_and_replay(self):
        session = Session(arithmetic())
        calls = []

        def send(message):
            if calls:
                self.assertEqual(message["base"], session.revision)
            calls.append(message["op"])
            reply = session.dispatch(json.loads(json.dumps(message)))
            return json.loads(json.dumps(reply, allow_nan=False))

        initial = session.revision
        result = optimize(send, objective="size", rounds=3, budget=12)
        self.assertNotIn("validate", calls)
        self.assertEqual(result["initial"], initial)
        first, last = result["rounds"]
        self.assertLess(first["after"][0], first["before"][0])
        self.assertEqual(first["after"], last["before"])
        self.assertNotIn("after", last)
        for info in result["rounds"]:
            self.assertLessEqual(info["examined"], 12)
            self.assertLessEqual(info["queries"], 12)
        replay = Session(arithmetic())
        self.assertEqual(replay.dispatch(result["patch"])["revision"], result["revision"])
        self.assertEqual(replay.compiled.cubin, session.compiled.cubin)

    def test_objective_validation_and_stale_client(self):
        for options in (dict(budget=3), dict(rounds=0), dict(rounds=True),
                        dict(path=1), dict(pressure_file="R"),
                        dict(objective="cycles"), dict(objective="cycles", latencies={"*": 10}),
                        dict(cases=[{}])):
            s = Session(guarded_load())
            before = s.revision
            with self.assertRaises(ValueError):
                optimize(s.dispatch, **options)
            self.assertEqual(s.revision, before)
        s = Session(arithmetic())

        def concurrent(request):
            if request["op"] == "apply":
                change = {"op": "lock", "id": "mul"}
                self.assertTrue(s.dispatch({"op": "apply", "base": s.revision, "edits": [change]})["ok"])
            return s.dispatch(request)

        with self.assertRaisesRegex(ValueError, "stale_revision"):
            optimize(concurrent, objective="size")
        self.assertEqual(s.dispatch({"op": "inspect"})["locked"], ["mul"])
        self.assertEqual(len(s.compiled.ids), 3)

    def test_comparison_failure_stops_before_applying(self):
        s = Session(arithmetic())
        initial = s.revision

        def executor(request):
            if request["op"] == "validate":
                self.assertEqual(request["reference"], "initial")
                if request["edits"]:
                    return dict(ok=False, kind="mismatch", error="candidate changed a buffer")
                return dict(ok=True, backend="test")
            return s.dispatch(request)

        with self.assertRaisesRegex(ValueError, "mismatch"):
            optimize(executor, objective="size", cases=[{}])
        self.assertEqual(s.revision, initial)


def fib_case():
    a, b, values = 0, 1, []
    for _ in range(64):
        values.append(a)
        a, b = b, (a + b) & 0xffffffff
    return {"block": [64], "args": [{"buffer": "out"}], "buffers": {"out": {"size": 256}},
            "expected": {"out": struct.pack("<64I", *values).hex()}}


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class Integration(unittest.TestCase):
    def test_combined_fusion(self):
        k = select_ir(SOURCE)
        s = Session(k, order_strategy="default")
        result = optimize(s.dispatch, objective="size", rounds=1, budget=12)
        best, = result["rounds"]
        self.assertEqual(best["after"][0], best["before"][0] - 2)
        self.assertEqual(sum(e["op"] == "rewrite_region" for e in best["edits"]), 2)
        self.assertIn("PRMT", s.compiled.sass)
        self.assertIn("IMAD ", s.compiled.sass)
        replay = Session(k, order_strategy="default")
        self.assertTrue(replay.dispatch(result["patch"])["ok"])
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)

    def compare(self, backend):
        with TemporaryDirectory() as directory:
            d = Path(directory)
            image, patch, report, cases = [d / name for name in ("test.cubin", "patch", "report", "cases")]
            compiler = ["llvm-sass/examples/loop.ll", "--schedule", "tuned"]
            cmd = [sys.executable, "-m", "sassllvm.editor_optimize", "--objective", "cycles",
                   "--latencies", '{"*":12}', "--budget", "20", "--cases", str(cases),
                   "--report", str(report), "-o", str(patch), "--", *compiler,
                   "--allow-execution", backend, "--emit", "cubin", "-o", str(image)]
            if backend == "gpu":
                cmd[3:3] = ["--timing", '{"pairs":3,"batch":8}']
            cases.write_text(json.dumps([fib_case()]))
            subprocess.run(cmd, cwd=ROOT, check=True)
            stats = json.loads(report.read_text())
            self.assertEqual(stats["validation"]["backend"], backend)
            if backend == "gpu":
                self.assertEqual(stats["timing"]["reference_revision"], stats["initial"])
                self.assertEqual(stats["timing"]["candidate_revision"], stats["revision"])
                measured, = stats["timing"]["cases"]
                self.assertEqual(len(measured["candidate"]["samples_us"]), 3)
                self.assertEqual(measured["checked_graphs"]["candidate"], 8)
            else:
                self.assertNotIn("timing", stats)
            first = stats["rounds"][0]
            self.assertLess(first["after"][0], first["before"][0])
            self.assertEqual(first["path"], first["next_path"])
            replay = subprocess.check_output([sys.executable, "-m", "sassllvm", *compiler,
                                              "--patch", str(patch), "--emit", "cubin"], cwd=ROOT)
            self.assertEqual(replay, image.read_bytes())

            # A failed baseline check must not emit either a patch or a cubin.
            cases.write_text(json.dumps([dict(fib_case(), expected={"out": "00" * 256})]))
            for path in (patch, report, image):
                path.write_text("sentinel")
            failed = subprocess.run(cmd, cwd=ROOT, capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn(b"mismatch", failed.stderr)
            for path in (patch, report, image):
                self.assertEqual(path.read_text(), "sentinel")

    def test_cli_semu(self):
        try:
            find_semu()
        except ValidationError as error:
            self.skipTest(str(error))
        self.compare("semu")

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_gpu_loop_and_double_fusion(self):
        self.compare("gpu")
        s = Session(select_ir(SOURCE), allow_execution="gpu", order_strategy="default")
        original = len(s.compiled.ids)
        result = optimize(s.dispatch, objective="size", rounds=2, budget=12, cases=[vector(197)])
        self.assertEqual(result["validation"], {"backend": "gpu", "cases": 1})
        self.assertEqual(len(s.compiled.ids), original - 2)


if __name__ == "__main__":
    unittest.main()
