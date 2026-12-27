"""Costs for alternative latency assumptions on one verified schedule."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.editor_scenarios import project
from test_editor_orders import guarded_load
from test_editor_timing import report


HIT = {"hit": {"*": 8, "LDG": 44}}
MISS = {"miss": {"*.rd_sb": 13, "*.wr_sb": 300}, "unknown": {}}


class ScenarioCache(unittest.TestCase):
    def test_repricing_matches_fresh_reports_and_keeps_old_values(self):
        for source in (
            "LDG.E R8,[{R2,R3}]; MOV R2,R1; MOV R9,R8; EXIT;",
            "@P0 EXIT; LDG.E R8,[{R2,R3}]; IADD R9,PT,R8,1; EXIT;",
            "#def_label(loop) IADD R8,PT,R9,R1; LDG.E R9,[{R4,R5}]; @P0 BRA #label(loop); EXIT;",
            "#def_label(top) MOV R1,R2; #def_label(inner) MOV R2,R3; "
            "@P1 BRA #label(inner); @P0 BRA #label(top); EXIT;",
            "LDGDEPBAR; LDGDEPBAR; DEPBAR.LE SB2, 1; EXIT;",
            "LDGDEPBAR; DEPBAR.LE SB2, UR4;",
        ):
            with self.subTest(source=source):
                old = report(source, HIT)
                for table in (MISS, {}, HIT):
                    saved = deepcopy(old)
                    new = project(old, table)
                    self.assertEqual(new, report(source, table))
                    self.assertEqual(old, saved)
                    old = new

    def test_cache_reused_for_current_candidate_and_committed_image(self):
        s = Session(guarded_load())
        query = dict(op="trace", path=1, edits=[{"op": "order"}])
        first = s.dispatch(dict(query, scenario="hit", scenarios=HIT))
        self.assertTrue(first["candidate"]["ok"])
        with patch("sassllvm.editor._check", side_effect=AssertionError("repeated verification")):
            second = s.dispatch(dict(query, scenario="miss", scenarios=MISS))
            self.assertGreater(second["cycles"], first["cycles"])
            self.assertGreater(second["candidate"]["cycles"], first["candidate"]["cycles"])
            self.assertEqual(s.dispatch(dict(query, scenario="hit", scenarios=HIT)), first)
            commit = s.dispatch(dict(op="apply", base=s.revision, edits=query["edits"]))
            self.assertEqual(commit["revision"], first["candidate"]["revision"])
            self.assertEqual(commit["summary"]["paths"][1]["scenarios"], {})
            after = s.dispatch(dict(op="trace", path=1, scenario="miss", scenarios=MISS))
            self.assertEqual(after["rows"], second["candidate"]["rows"])

    def test_client_mutations_and_invalid_events_cannot_corrupt_cache(self):
        s = Session(guarded_load())
        query = dict(op="check", scenarios=deepcopy(HIT))
        result = s.dispatch(query)
        saved = deepcopy(result)
        result["paths"][1]["scenarios"]["hit"]["cycles"] = -99
        query["scenarios"]["hit"]["LDG"] = -1
        self.assertFalse(s.dispatch(query)["ok"])
        query["scenarios"]["hit"]["LDG"] = 1234
        changed = s.dispatch(query)
        self.assertGreater(changed["paths"][1]["scenarios"]["hit"]["cycles"],
                           saved["paths"][1]["scenarios"]["hit"]["cycles"])
        self.assertEqual(s.dispatch(dict(op="check", scenarios=HIT)), saved)


if __name__ == "__main__":
    unittest.main()
