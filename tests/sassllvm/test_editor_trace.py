"""Scenario-specific attribution of scoreboard delays, including loop carry."""
from fractions import Fraction
import json
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_scenarios import _estimate
from sassllvm.editor_trace import _issues, timeline
from test_editor_orders import guarded_load
from test_editor_timing import _simulate, report


COLD = {"op": "trace", "scenario": "cold", "scenarios": {"cold": {"*": 12, "LDG": 80}}}


class Timeline(unittest.TestCase):
    def test_shared_wait_charges_only_the_latest_claim(self):
        table = {"LDG": 100}
        data = report("LDG.E R8,[{R2,R3}]; LDG.E R9,[{R4,R5}]; IADD R10,PT,R8,R9; EXIT;",
                      {"cold": table})
        trace = timeline(data, 0, "cold", table)
        self.assertIsNone(trace["rows"][0]["distance"])
        waiter = trace["rows"][2]
        self.assertEqual((waiter["arrival"], waiter["issue"], waiter["wait_cycles"]), (3, 101, 98))
        self.assertEqual([c["producer"] for c in waiter["claims"]], ["i0", "i1"])
        self.assertEqual([c["remaining"] for c in waiter["claims"]], [97, 98])
        self.assertEqual([c["limiting"] for c in waiter["claims"]], [False, True])
        self.assertEqual(trace["cycles"], trace["encoded_cycles"] + 98)
        self.assertEqual(trace["delayed_issues"], 1)

    def test_wait_carried_from_prior_iteration(self):
        table = {"LDG": 50}
        data = report("#def_label(loop) IADD R8,PT,R9,R1; LDG.E R9,[{R4,R5}]; "
                      "@P0 BRA #label(loop); EXIT;", {"cold": table})
        trace = timeline(data, 0, "cold", table)
        head, load, latch = trace["rows"]
        event, = head["claims"]
        self.assertEqual(event["iteration"], -1)
        self.assertEqual(event["producer"], load["id"])
        self.assertEqual(event["issued"], load["issue"] - trace["cycles"])
        self.assertEqual(head["arrival"], 0)
        self.assertEqual(head["issue"], event["issued"] + 50)
        self.assertEqual(head["distance"], head["issue"] + latch["stall"])
        self.assertGreater(head["wait_cycles"], 0)
        self.assertEqual(trace["wait_cycles"], head["wait_cycles"])
        self.assertEqual(latch["issue"] + latch["stall"], trace["cycles"])

    def test_periodic_offsets_can_be_fractional(self):
        # A recurrence over two iterations. Issue times are phases in
        # the constant-period model, with exact arithmetic internally.
        trace = [(4, {0}, [(2, "A", "wr_sb")]), (1, {1}, [(0, "B", "wr_sb")]),
                 (2, {2}, [(1, "C", "wr_sb")])]
        table = {"A": 38, "B": 82, "C": 93}
        self.assertEqual(_estimate(trace, table, True)["cycles"], 106.5)
        issues = [issue for _, issue, _ in _issues(trace, table, True)]
        self.assertEqual(issues, [Fraction(133, 2), 91, Fraction(209, 2)])
        self.assertEqual(issues[-1] + 2, _simulate(trace, table))

    def test_periodic_solution_matches_simulation(self):
        rng = Random(5)
        for _ in range(200):
            trace, table = [], {}
            for i in range(rng.randrange(1, 12)):
                waits = set(rng.choices(range(3), k=rng.randrange(4)))
                claims = [(sb, str(i), "wr_sb") for sb in rng.choices(range(3), k=rng.randrange(3))]
                table[str(i)] = rng.randrange(100)
                trace.append((rng.randrange(1, 6), waits, claims))
            rows = list(_issues(trace, table, True))
            period = rows[-1][1] + trace[-1][0]
            self.assertEqual(period, _simulate(trace, table))
            for index, (arrival, issue, events) in enumerate(rows):
                self.assertEqual(issue, max([arrival, *(due for due, _ in events)]))
                for due, (sb, src, iteration, start, latency, _) in events:
                    self.assertIn(sb, trace[index][1])
                    self.assertEqual(start, rows[src][1] + iteration * period)
                    self.assertEqual(due, start + latency)


class API(unittest.TestCase):
    def test_preview_trace_reuses_verified_candidate(self):
        s = Session(guarded_load())
        rev = s.revision
        trial = s.dispatch(dict(COLD, path=1, edits=[{"op": "order"}]))
        self.assertTrue(trial["ok"], trial.get("error"))
        self.assertEqual(s.revision, rev)
        after = trial["candidate"]
        self.assertTrue(after["ok"], after.get("error"))
        self.assertEqual(after["delta"]["cycles"], after["cycles"] - trial["cycles"])
        self.assertLess(after["cycles"], trial["cycles"])
        self.assertEqual(trial["choices"], after["choices"])
        # An earlier source release can make a later wait shorter while
        # the producer's absolute completion time remains unchanged.
        by_id = {r["id"]: r for r in after["rows"]}
        user = next(r for r in trial["rows"] if r["id"] == "user")
        self.assertEqual(by_id["user"]["issue"], user["issue"])
        self.assertLess(by_id["user"]["wait_cycles"], user["wait_cycles"])
        self.assertEqual(by_id["other"]["claims"][0]["field"], "rd_sb")
        with patch("sassllvm.editor.compile_kernel", side_effect=AssertionError("uncached candidate")):
            result = s.dispatch({"op": "apply", "base": rev, "edits": after["edits"]})
        self.assertEqual(result["revision"], after["revision"])

    def test_paging_unknown_latency_and_rollback(self):
        s = Session(guarded_load())
        rev = s.revision
        full = s.dispatch(dict(COLD, path=1))
        short = s.dispatch(dict(COLD, path=1, compact=True, around="user", limit=1))
        self.assertEqual(short["page"]["unit"], "trace")
        self.assertEqual(short["row_count"], len(full["rows"]))
        self.assertEqual(short["cycles"], full["cycles"])
        self.assertEqual(len(short["rows"]), 1)
        self.assertTrue(all(c["limiting"] for c in short["rows"][0]["claims"]))
        self.assertEqual(s.dispatch(dict(COLD, path=1, ids=[]))["rows"], [])
        missing = dict(COLD, scenarios={"cold": {}})
        self.assertTrue(s.dispatch(dict(missing, path=0))["ok"])
        self.assertIn("LDG", s.dispatch(dict(missing, path=1))["error"])
        for override in ({}, {"scenario": ""}, {"path": True}, {"path": 2},
                         {"path": 1, "limit": 0}, {"path": 0, "around": "ld"}):
            self.assertFalse(s.dispatch(dict(COLD, **override))["ok"])
        edit = {"op": "move", "id": "user", "before": "ld"}
        failure = s.dispatch(dict(COLD, path=1, edits=[edit]))
        self.assertTrue(failure["ok"])
        self.assertEqual(failure["candidate"]["kind"], "order")
        self.assertEqual(s.revision, rev)

    @unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
    def test_real_examples_and_both_timing_profiles(self):
        for name in ("vadd", "loop", "inline", "tensor"):
            k = select_ir((ROOT / f"llvm-sass/examples/{name}.ll").read_bytes())
            for mode in ("default", "tuned"):
                s = Session(k, schedule_mode=mode)
                paths = s.dispatch({"op": "check", "scenarios": COLD["scenarios"]})["paths"]
                for index, path in enumerate(paths):
                    response = s.dispatch(dict(COLD, path=index, edits=[{"op": "order"}]))
                    self.assertTrue(response["ok"], response.get("error"))
                    self.assertEqual(response["cycles"], path["scenarios"]["cold"]["cycles"])
                    self.assertEqual([r["pc"] for r in response["rows"]], path["path"])
                    self.assertTrue(response["candidate"]["ok"])
                    json.dumps(response, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
