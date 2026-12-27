"""Costs for alternative latency assumptions on one verified schedule."""
from copy import deepcopy
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.editor_groups import ordered_groups
from sassllvm.editor_latency import Producer, bind_sites
from sassllvm.editor_scenarios import _estimate, project, validate_scenarios
from sassllvm.editor_trace import _issues, timeline
from test_editor_groups import simulate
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


class SiteOverrides(unittest.TestCase):
    def test_two_events_in_one_template_and_latency_precedence(self):
        source = "LDG.E R8,[{R2,R3}]; LDG.E R9,[{R4,R5}]; IADD R10,PT,R8,R9; EXIT;"
        table = {"*": 1, "*.wr_sb": 10, "LDG": 30, "LDG.wr_sb": 50,
                 "sites": [{"id": "read", "part": 1, "mnemonic": "LDG", "wr_sb": 120}]}
        data = report(source, {"cold": table}, ids=("read", "read", "sum", "exit"))
        group, = data["rows"][2]["waits"]
        self.assertEqual([c["remaining"]["cold"] for c in group["claims"]], [47, 118])
        trace = timeline(data, 0, "cold", table)
        claims = trace["rows"][2]["claims"]
        self.assertEqual([(c["part"], c["latency"]) for c in claims], [(0, 50), (1, 120)])
        self.assertEqual(trace["wait_cycles"], 118)
        partial = project(data, {"only_one": {"sites": table["sites"]}})
        self.assertEqual(partial["paths"][0]["scenarios"]["only_one"]["missing"], ["LDG.wr_sb"])

    def test_hoisting_before_producer_keeps_both_field_overrides(self):
        s = Session(guarded_load())
        move = [dict(op="move", id="other", before="ld")]
        table = {"*": 1, "LDG.wr_sb": 20, "LDG.rd_sb": 8,
                 "sites": [dict(id="ld", mnemonic="LDG", wr_sb=180, rd_sb=0)]}
        query = dict(path=1, scenario="case", scenarios={"case": table})
        trace = s.dispatch(dict(op="trace", edits=move, **query))
        for pc, result in enumerate((trace, trace["candidate"]), 1):
            self.assertTrue(result["ok"])
            events = [c for row in result["rows"] for c in row["claims"]]
            self.assertEqual({(c["pc"], c["field"], c["latency"]) for c in events},
                             {(pc, "wr_sb", 180), (pc, "rd_sb", 0)})
        preview = s.dispatch(dict(op="preview", candidates=[move], objective="cycles", **query))
        self.assertEqual(preview["candidate_cycles"], [trace["candidate"]["cycles"]])
        self.assertEqual(preview["baseline_cycles"], trace["cycles"])
        skip = s.dispatch(dict(query, op="trace", path=0))
        self.assertEqual(skip["cycles"], skip["encoded_cycles"])

    def test_older_commits_keep_their_own_latency(self):
        source = "#def_label(loop) LDGDEPBAR; LDGDEPBAR; DEPBAR.LE SB0,5; @P0 BRA #label(loop); EXIT;"
        table = {"sites": [dict(id="i0", wr_sb=29), dict(id="i1", wr_sb=112)]}
        trace = timeline(report(source, {"case": table}), 0, "case", table)
        self.assertEqual(trace["cycles"], 30.5)
        claims = trace["rows"][2]["claims"]
        self.assertEqual([(c["producer"], c["iteration"], c["latency"], c["limiting"]) for c in claims],
                         [("i1", -3, 112, True), ("i0", -2, 29, False)])
        for c in claims:
            start = trace["rows"][c["pc"]]["issue"] + c["iteration"] * trace["cycles"]
            self.assertEqual(c["issued"], start)
            self.assertEqual(c["due"], start + c["latency"])

    def test_unknown_or_invalid_override_rejected_atomically(self):
        s = Session(guarded_load())
        good = dict(id="ld", wr_sb=1)
        bad = [None, {}, [3], [dict(id="ld")], [dict(good, part=False)],
               [dict(good, part=-1)], [dict(good, foo=3)], [dict(good, wr_sb=False)],
               [dict(good, id=1)], [dict(good, mnemonic="LDG.E")], [good, dict(good, part=0)]]
        for sites in bad:
            with self.subTest(sites=sites), self.assertRaises(ValueError):
                validate_scenarios({"case": {"sites": sites}})
        s.dispatch(dict(op="check"))
        before = s.revision
        for sites in (*bad, [dict(good, part=1)], [dict(good, id="typo")], [dict(good, mnemonic="STG")]):
            request = dict(op="apply", base=before, edits=[dict(op="order")],
                           scenarios={"case": {"sites": sites}})
            self.assertEqual(s.dispatch(request)["kind"], "scenario")
            self.assertEqual(s.revision, before)
        self.assertEqual(s.dispatch(dict(op="patch"))["patch"]["edits"], [])

    def test_mixed_ordered_streams_against_explicit_event_queue(self):
        for seed in range(200):
            rng = Random(seed)
            trace, partial, rows, sites, values = [], {}, [], [], {}
            for i in range(rng.randrange(3, 16)):
                waits = {sb for sb in range(3) if rng.randrange(6) == 0}
                if i < 2 or rng.randrange(4) == 0:
                    board = i if i < 2 else rng.randrange(2)
                    waits.discard(board)
                    partial[i] = board, rng.randint(1, 6)
                claims = []
                if rng.randrange(3):
                    board = rng.randrange(3)
                    event = Producer("LDG" if board == 2 else "LDGDEPBAR", str(i // 2), i % 2)
                    rows.append(dict(event._asdict(), opcode=event.mnemonic))
                    values[event] = rng.randrange(180)
                    sites.append(dict(id=event.id, part=event.part, wr_sb=values[event]))
                    claims.append((board, event, "wr_sb"))
                trace.append((rng.randint(1, 6), waits, claims))
            loop = bool(seed % 2)
            expected = simulate(trace, partial, values, loop)
            table = bind_sites(rows, {"case": {"sites": sites}})["case"]
            groups = ordered_groups(trace, partial, loop)
            self.assertEqual(_estimate(trace, table, loop, groups)["cycles"], float(expected))
            issues = list(_issues(trace, table, loop, groups))
            self.assertEqual(issues[-1][1] + trace[-1][0], expected)
            for _, _, events in issues:
                for due, (_, index, iteration, start, duration, _) in events:
                    self.assertEqual(start, issues[index][1] + iteration * expected)
                    self.assertEqual(duration, values[trace[index][2][0][1]])
                    self.assertEqual(start + duration, due)


if __name__ == "__main__":
    unittest.main()
