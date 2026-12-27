"""Periodic mixes of branch routes and trace matching after an edit."""
import json
import os
from pathlib import Path
from random import Random
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_edits import EditError
from sassllvm.editor_optimize import optimize
from sassllvm.editor_paths import path_changes
from sassllvm.editor_patterns import matching_pattern, with_pattern
from sassllvm.editor_scenarios import issue_trace
from sassllvm.editor_trace import timeline
from test_editor_groups import simulate
from test_editor_timing import report


THREE_ROUTES = ("#def_label(loop) @P0 BRA #label(end); @P1 BRA #label(use); "
                "LDG.E R9,[{R4,R5}]; BRA #label(end); #def_label(use) IADD R8,PT,R9,R1; "
                "#def_label(end) @P2 BRA #label(loop); EXIT;")
TABLE = {"*": 12, "LDG": 100}
SCENARIOS = {"cold": TABLE}
ALTERNATING = ROOT / "llvm-sass/examples/alternating.ll"


def trace(data, pattern):
    view = with_pattern(data, dict(pattern=pattern, scenarios=SCENARIOS))
    return timeline(view, len(view["paths"]) - 1, "cold", TABLE)


class Patterns(unittest.TestCase):
    def test_order_affects_carry_and_cyclic_rotations_preserve_cost(self):
        data = report(THREE_ROUTES, SCENARIOS)
        # 0 skips both, 1 consumes, 2 loads. A skipped iteration after a
        # load hides some of its latency before the consumer.
        costly, cheaper = trace(data, [0, 2, 1]), trace(data, [0, 1, 2])
        self.assertEqual(costly["cycles"], 126)
        self.assertEqual(cheaper["cycles"], 116)
        self.assertEqual(cheaper["cycles_per_iteration"], 116 / 3)
        self.assertEqual(trace(data, [1, 2, 0])["cycles"], 116)
        self.assertEqual(trace(data, [2, 0, 1] * 2)["cycles"], 232)
        self.assertEqual(trace(data, [0, 2])["cycles"], 100)
        self.assertEqual(len(data["paths"]), 3)
        self.assertEqual(cheaper["iteration_starts"], [0, 2, 6])
        wait = cheaper["rows"][4]
        event, = wait["claims"]
        self.assertEqual((wait["phase"], event["phase"], event["iteration"]), (1, 2, -2))
        self.assertEqual(event["issued"], cheaper["rows"][event["step"]]["issue"] - cheaper["cycles"])

    def test_repeated_async_wait_across_period_boundary(self):
        data = report("#def_label(loop) LDGDEPBAR; DEPBAR.LE SB0,3; @P0 BRA #label(loop); EXIT;",
                      {"cold": {"LDGDEPBAR": 80}})
        table = {"LDGDEPBAR": 80}
        view = with_pattern(data, dict(pattern=[0, 0], scenarios={"cold": table}))
        old = timeline(data, 0, "cold", table)
        new = timeline(view, 1, "cold", table)
        self.assertEqual(new["cycles_per_iteration"], old["cycles"])
        self.assertEqual([w["step"] for w in new["ordered_waits"]], [1, 4])
        for index in (1, 4):
            waiter = new["rows"][index]
            claim, = waiter["claims"]
            self.assertEqual(claim["iteration"], -3)
            self.assertEqual(claim["phase"], 1 - waiter["phase"])
            deferred = waiter["group_wait"]["deferred"]
            self.assertEqual([c["iteration"] for c in deferred], [-2, -1, 0])
            self.assertEqual([c["phase"] for c in deferred], [waiter["phase"], claim["phase"], waiter["phase"]])

    def test_random_patterns_and_reference_queue(self):
        data = report(THREE_ROUTES, SCENARIOS)
        rng = Random(120)
        for _ in range(120):
            pattern = rng.choices(range(3), k=rng.randint(1, 20))
            view = with_pattern(data, dict(pattern=pattern, scenarios=SCENARIOS))
            period = view["paths"][-1]
            stream, partial = issue_trace(view["rows"][pc] for pc in period["path"])
            values = {op: TABLE.get(op.mnemonic, TABLE["*"]) for _, _, writes in stream for _, op, _ in writes}
            expected = simulate(stream, partial, values, True)
            result = timeline(view, 3, "cold", TABLE)
            self.assertEqual(result["cycles"], expected)
            for row in result["rows"]:
                for c in row["claims"]:
                    count, phase = divmod(c["iteration"] + row["phase"], len(pattern))
                    self.assertEqual(phase, c["phase"])
                    producer = result["rows"][c["step"]]
                    self.assertEqual(c["issued"], producer["issue"] + count * expected)
                    self.assertEqual(producer["phase"], phase)

    def test_patterns_remap_by_choices_and_reject_mixed_headers(self):
        data = report(THREE_ROUTES, SCENARIOS)
        first = with_pattern(data, dict(pattern=[0, 2, 1], scenarios=SCENARIOS))
        reversed_paths = dict(data, paths=data["paths"][::-1])
        second = matching_pattern(first, reversed_paths, SCENARIOS)
        self.assertEqual(second["paths"][-1]["pattern"], [2, 0, 1])
        delta = path_changes(first["paths"], second["paths"])[-1]
        self.assertEqual((delta["before"], delta["after"], delta["scenarios"]["cold"]), (3, 3, 0))
        missing = dict(data, paths=data["paths"][:-1])
        self.assertIs(matching_pattern(first, missing, SCENARIOS), missing)
        self.assertIsNone(path_changes(first["paths"], missing["paths"])[3]["after"])
        loops = report("#def_label(top) MOV R1,R2; @P0 BRA #label(top); "
                       "#def_label(other) MOV R2,R3; @P1 BRA #label(other); EXIT;")
        with self.assertRaisesRegex(EditError, "same loop header"):
            with_pattern(loops, dict(pattern=[0, 1]))
        linear = report("NOP; EXIT;")
        with self.assertRaisesRegex(EditError, "concrete loop"):
            with_pattern(linear, dict(pattern=[0]))

    def test_different_latches_with_one_header(self):
        loops = report("#def_label(loop) @P0 BRA #label(loop); MOV R1,R2; @P1 BRA #label(loop); EXIT;")
        view = with_pattern(loops, dict(pattern=[0, 1, 0]))
        self.assertEqual(view["paths"][-1]["path"], [0, 0, 1, 2, 0])


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class API(unittest.TestCase):
    def setUp(self):
        self.kernel = select_ir(ALTERNATING.read_bytes())

    def test_compact_check_preview_trace_and_apply(self):
        s = Session(self.kernel, order_strategy="default", schedule_mode="tuned")
        settings = dict(pattern=[1, 0], scenarios=SCENARIOS)
        ordinary = s.dispatch(dict(op="check", compact=True, ids=[]))
        self.assertEqual(len(ordinary["paths"]), 2)
        check = s.dispatch(dict(op="check", compact=True, ids=[], **settings))
        self.assertEqual(len(check["paths"]), 3)
        options = dict(**settings, objective="cycles", scenario="cold")
        ranks = s.dispatch(dict(op="orders", compact=True, ids=[], **options))
        self.assertEqual(ranks["path"], 2)
        self.assertEqual(ranks["baseline_cycles"], check["paths"][2]["scenarios"]["cold"]["cycles"])
        winner = ranks["candidates"][0]
        query = dict(op="trace", scenario="cold", edits=winner["edits"], **settings)
        full = s.dispatch(query)
        self.assertEqual(full["candidate"]["cycles"], ranks["candidate_cycles"][0])
        self.assertEqual(full["candidate"]["delta"]["cycles_per_iteration"],
                         full["candidate"]["delta"]["cycles"] / 2)
        site = full["rows"][0]["id"]
        limited = s.dispatch(dict(query, ids=[site], compact=True))
        self.assertEqual([r["phase"] for r in limited["rows"]], [0, 1])
        self.assertEqual(s.dispatch(dict(op="check", compact=True, ids=[])), ordinary)
        applied = s.dispatch(dict(op="apply", edits=winner["edits"], base=s.revision, **settings))
        self.assertEqual(applied["revision"], winner["revision"])
        self.assertEqual(applied["summary"]["paths"][2]["pattern"], [1, 0])
        self.assertEqual(len(s.dispatch(dict(op="check"))["paths"]), 2)

    def test_invalid_pattern_rejected_before_edit(self):
        s = Session(self.kernel)
        initial = s.revision
        for pattern in (None, [], {}, -1, [True], [2], [-1], ["1"], [0] * 65):
            req = dict(op="apply", edits=[dict(op="order")], base=initial, pattern=pattern)
            self.assertEqual(s.dispatch(req)["kind"], "invalid_edit")
            self.assertEqual(s.revision, initial)
        bad = dict(op="orders", path=0, pattern=[0, 1], objective="cycles", scenario="cold", scenarios=SCENARIOS)
        self.assertIn("either path or pattern", s.dispatch(bad)["error"])

    def test_cli_search_and_patch_replay(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            patch, log = folder / "patch.json", folder / "log.json"
            cmd = [sys.executable, "-m", "sassllvm.editor_optimize", "--objective", "cycles",
                   "--pattern", "[1,0]", "--latencies", json.dumps(TABLE), "--budget", "8",
                   "--report", str(log), "-o", str(patch), "--", str(ALTERNATING), "--schedule", "tuned"]
            subprocess.run(cmd, check=True, cwd=ROOT)
            stats = json.loads(log.read_text())
            self.assertEqual(stats["ranking"]["pattern"], [1, 0])
            s = Session(self.kernel, order_strategy="default", schedule_mode="tuned")
            self.assertEqual(s.dispatch(json.loads(patch.read_text()))["revision"], stats["revision"])
            with self.assertRaisesRegex(ValueError, "pattern"):
                optimize(s.dispatch, objective="cycles", latencies=TABLE, path=0, pattern=[1, 0])

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_replay_on_alternating_load_and_multiply_loop(self):
        samples = list(range(128))
        pack = lambda values: struct.pack("<128I", *values).hex()
        cases = []
        for n in (0, 1, 2, 7, 18, 32):
            values = [0] * 128
            for i in range(n):
                values = [(3 * a if i % 2 else a + b) & 0xffffffff for a, b in zip(values, samples)]
            cases.append(dict(block=[128], args=[{"buffer": "out"}, {"buffer": "src"}, {"int": n}],
                              buffers={"out": {"size": 512}, "src": {"hex": pack(samples), "readonly": True}},
                              expected={"out": pack(values)}))
        for mode in ("default", "tuned"):
            s = Session(self.kernel, order_strategy="default", schedule_mode=mode, allow_execution="gpu")
            result = optimize(s.dispatch, objective="cycles", pattern=[1, 0], latencies=TABLE, cases=cases, budget=8)
            replay = Session(self.kernel, order_strategy="default", schedule_mode=mode)
            self.assertTrue(replay.dispatch(result["patch"])["ok"])
            self.assertEqual(s.compiled.cubin, replay.compiled.cubin)


if __name__ == "__main__":
    unittest.main()
