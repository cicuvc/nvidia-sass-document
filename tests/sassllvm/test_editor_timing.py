"""Check schedule explanations against the physical sm120 scheduler."""
import json
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import import_sass
from sassllvm.editor_paths import path_changes
from sassllvm.editor_scenarios import _estimate, validate_scenarios
from sassllvm.editor_timing import explain


def report(source, scenarios=None, *, ids=None, reuse=False):
    f = import_sass(source).schedule(reuse=reuse)
    before = f.encode()
    if ids is None:
        ids = [f"i{i.id}" for i in f.instructions]
    result = explain(f, ids, scenarios)
    assert before == f.encode()
    return json.loads(json.dumps(result, allow_nan=False))


class Timing(unittest.TestCase):
    def test_issue_limits_and_expanded_instruction(self):
        data = report("FFMA R11,R0,R1,R2; FFMA R20,R11,R1,R2; EXIT;", ids=("f", "f", "e"))
        x, y, _ = data["rows"]
        self.assertEqual((x["part"], y["part"]), (0, 1))
        self.assertEqual((y["issue"], y["distance"], y["idle_before"]), (4, 4, 3))
        limit, = y["limits"]
        self.assertEqual(limit["producer"], "f")
        self.assertEqual(limit["path"], [0, 1])
        self.assertIn("GPR[11]", limit["rule"])
        self.assertEqual(limit["required"], 4)
        self.assertEqual(limit["extra_slots"], 3)
        self.assertEqual(limit["covered_before_last_issue"], 0)

    def test_shared_board_and_scenarios(self):
        data = report("LDG.E R8,[{R2,R3}]; LDG.E R9,[{R4,R5}]; IADD R10,PT,R8,R9; EXIT;",
                      {"cold": {"LDG": 100}, "unspecified": {}})
        waiter = data["rows"][2]
        group, = waiter["waits"]
        self.assertEqual([c["producer"] for c in group["claims"]], ["i0", "i1"])
        self.assertEqual([c["elapsed"] for c in group["claims"]], [3, 2])
        self.assertEqual(group["claims"][1]["remaining"], {"cold": 98, "unspecified": None})
        self.assertTrue(any("claim to req" in e["rule"] for e in waiter["limits"]))
        costs = data["paths"][0]["scenarios"]
        self.assertEqual(costs["cold"]["cycles"], data["static_stall_sum"] + 98)
        self.assertIsNone(costs["unspecified"]["cycles"])
        self.assertEqual(costs["unspecified"]["missing"], ["LDG.wr_sb"])

    def test_bank_demand_with_real_reuse_marks(self):
        source = "FFMA R20,R4,R5,R6; FFMA R21,R4,R5,R6; EXIT;"
        off, on = report(source), report(source, reuse=True)
        self.assertEqual(off["banks"]["hot_conflicts"], 2)
        self.assertEqual(on["banks"]["conflicts"], 2)
        self.assertEqual(on["banks"]["hot_conflicts"], 1)
        self.assertEqual(on["reuse_marks"], 3)
        self.assertEqual(on["rows"][0]["reuse"], ["Ra", "Rb", "Rc"])
        self.assertEqual(on["rows"][1]["banks"]["reused"], [4, 5, 6])

    def test_distinguishes_source_release(self):
        data = report("LDG.E R8,[{R2,R3}]; MOV R2,R1; MOV R9,R8; EXIT;",
                      {"one": {"LDG": 30}, "all": {"LDG": 30, "*.rd_sb": 10}})
        a = data["rows"][1]["waits"][0]["claims"][0]
        self.assertEqual(a["field"], "rd_sb")
        self.assertEqual(a["words"], ["R2", "R3"])
        self.assertEqual(a["conflicts"], ["R2"])
        self.assertEqual(a["remaining"]["all"], 10 - a["elapsed"])
        self.assertIsNone(a["remaining"]["one"])
        # Both readiness times are measured from the same LDG issue.
        self.assertEqual(data["paths"][0]["scenarios"]["all"]["cycles"], 32)

    def test_backedge(self):
        simple = report("#def_label(loop) IADD R8,PT,R8,R1; @P0 BRA #label(loop); EXIT;")
        self.assertEqual(simple["rows"][0]["limits"][0]["path"], [0, 1, 0])
        self.assertEqual(simple["blocks"][0]["incoming"], [{"id": "i1", "pc": 1, "distance": 5}])
        body = report("#def_label(loop) IADD R8,PT,R9,R1; LDG.E R9,[{R4,R5}]; "
                      "@P0 BRA #label(loop); EXIT;", {"cold": {"LDG": 50}})
        cycle, = body["paths"]
        self.assertEqual(cycle["scope"], "loop")
        self.assertEqual(cycle["path"], [0, 1, 2])
        self.assertEqual(cycle["scenarios"]["cold"]["cycles"], 50 + body["rows"][1]["issue"])
        self.assertEqual(body["rows"][0]["waits"][0]["claims"][0]["pc"], 1)

    def test_scenarios_follow_each_acyclic_arm(self):
        data = report("@P0 BRA #label(done); LDG.E R8,[{R2,R3}]; IADD R9,PT,R8,1;"
                      "#def_label(done) EXIT;", {"cold": {"*": 100}, "missing": {}})
        arms = {p["choices"][0]["edge"]: p for p in data["paths"]}
        skip, read = arms["branch"], arms["next"]
        self.assertEqual(skip["path"], [0, 3])
        self.assertEqual(read["path"], [0, 1, 2, 3])
        self.assertEqual(read["choices"], [{"id": "i0", "part": 0, "edge": "next"}])
        self.assertEqual(skip["scenarios"]["missing"]["cycles"], skip["encoded_cycles"])
        self.assertIn("LDG.wr_sb", read["scenarios"]["missing"]["missing"])
        self.assertGreater(read["scenarios"]["cold"]["cycles"], read["encoded_cycles"])
        for p in data["paths"]:
            self.assertEqual(p["scope"], "path")
            self.assertEqual(p["encoded_cycles"], sum(data["rows"][pc]["controls"]["stall"]
                                                      for pc in p["path"]))

    def test_conditional_exit_and_backward_jump(self):
        exits = report("@P0 EXIT; MOV R3,R4; EXIT;")
        self.assertEqual({p["choices"][0]["edge"]: p["path"] for p in exits["paths"]},
                         {"exit": [0], "next": [0, 1, 2]})
        acyclic = report("BRA #label(start); #def_label(done) EXIT; "
                         "#def_label(start) @P0 BRA #label(done); MOV R0,R1; EXIT;")
        self.assertEqual(sorted(p["path"] for p in acyclic["paths"]), [[0, 2, 1], [0, 2, 3, 4]])
        loop = report("#def_label(head) BRA #label(body); #def_label(latch) @P0 BRA #label(head);"
                      "EXIT; #def_label(body) IADD R0,PT,R0,1; BRA #label(latch);", {"all": {"*": 4}})
        path, = loop["paths"]
        self.assertEqual(path["scope"], "loop")
        self.assertEqual(path["path"], [0, 3, 4, 1])
        self.assertEqual(path["backedge"], [1, 0])
        self.assertEqual(path["choices"], [{"id": "i1", "part": 0, "edge": "branch"}])

    def test_bound_acyclic_enumeration(self):
        def arms(n):
            instructions = [f"@P0 BRA #label(h{i}); MOV R0,R2; #def_label(h{i})" for i in range(n)]
            return report(" ".join([*instructions, "EXIT;"]))["paths"]

        exact, truncated = arms(4), arms(8)
        self.assertEqual(len(exact), 16)
        self.assertFalse(any(p.get("truncated") for p in exact))
        self.assertEqual(len({tuple(p["path"]) for p in truncated}), 16)
        self.assertTrue(all(p["truncated"] for p in truncated))

    def test_repeated_loop_arms(self):
        trial = "#def_label(loop) @P0 BRA #label(next); LDG.E R8,[{R2,R3}]; IADD R9,PT,R8,1; " \
                "#def_label(next) @P1 BRA #label(loop); EXIT;"
        scenarios = {"cold": {"*": 100}, "missing": {}}
        before = report(trial, scenarios)
        skip, read = before["paths"]
        self.assertTrue(all(p["iteration_pattern"] == "repeat" for p in (skip, read)))
        self.assertEqual(skip["path"], [0, 3])
        self.assertEqual(read["path"], [0, 1, 2, 3])
        self.assertEqual(skip["scenarios"]["missing"]["cycles"], skip["encoded_cycles"])
        self.assertIsNone(read["scenarios"]["missing"]["cycles"])
        self.assertGreater(read["scenarios"]["cold"]["cycles"], read["encoded_cycles"])
        after = report(trial.replace("LDG", "NOP; LDG"), scenarios,
                       ids=("i0", "pad", "i1", "i2", "i3", "i4"))
        changes = path_changes(before["paths"], after["paths"][::-1])
        self.assertEqual([d["after"] for d in changes], [1, 0])
        self.assertEqual(changes[0]["scenarios"]["cold"], 0)
        self.assertEqual(changes[1]["scenarios"]["cold"], 1)
        self.assertIsNone(changes[1]["scenarios"]["missing"])

    def test_alternative_latches_and_bound(self):
        body = "#def_label(loop) @P0 BRA #label(loop); MOV R1,R2; @P1 BRA #label(loop); EXIT;"
        self.assertEqual([p["path"] for p in report(body)["paths"]], [[0], [0, 1, 2]])
        arms = [f"@P0 BRA #label(h{i}); MOV R0,R2; #def_label(h{i})" for i in range(6)]
        paths = report(" ".join(["#def_label(top)", *arms, "@P1 BRA #label(top); EXIT;"]))["paths"]
        self.assertEqual(len({tuple(p["path"]) for p in paths}), 16)
        self.assertTrue(all(p["truncated"] for p in paths))

    def test_paths_outside_model(self):
        data = report("#def_label(outer) MOV R1,R2; #def_label(inner) MOV R2,R3; "
                      "@P1 BRA #label(inner); @P0 BRA #label(outer); EXIT;", {"toy": {"*": 1}})
        inner, outer = data["paths"]
        self.assertEqual(inner["path"], [1, 2])
        self.assertEqual(outer["unsupported"], "nested backedge")
        dynamic = report("LDGDEPBAR; DEPBAR.LE SB2, UR4;", {"toy": {"*": 3}})
        self.assertIn("unsupported", dynamic["paths"][0]["scenarios"]["toy"])
        threshold = report("LDGDEPBAR; LDGDEPBAR; DEPBAR.LE SB2, 1;", {"toy": {"*": 3}})
        self.assertEqual(threshold["paths"][0]["scenarios"]["toy"]["cycles"], 7)
        wait, = threshold["rows"][2]["waits"]
        self.assertEqual(wait["threshold"], 1)
        self.assertFalse(wait["drain"])
        self.assertEqual([c["remaining"] for c in wait["claims"]], [{"toy": None}] * 2)

    def test_scenario_validation(self):
        for bad in ([], {"one": []}, {"one": {"LDG": False}}, {"n": {"ldg": 3}},
                    {"t": {"*.rw_sb": 3}}, {"e": {"*": -1}}):
            with self.assertRaises(ValueError):
                validate_scenarios(bad)
        with self.assertRaisesRegex(ValueError, "missing controls"):
            explain(import_sass("EXIT;"), ("end",))

    def test_steady_state_matches_event_simulation(self):
        rng = Random(120)
        for _ in range(200):
            trace, table = [], {}
            for i in range(rng.randrange(1, 16)):
                waits = set(rng.choices(range(3), k=rng.randrange(4)))
                claims = [(sb, str(i), "wr_sb") for sb in rng.choices(range(3), k=rng.randrange(3))]
                table[str(i)] = rng.randrange(100)
                trace.append((rng.randrange(1, 5), waits, claims))
            expected = _simulate(trace, table)
            self.assertEqual(_estimate(trace, table, True)["cycles"], expected)


def _simulate(trace, table):
    ready, time, seen = {}, 0, {}
    for iteration in range(1000):
        state = tuple(sorted((sb, age - time) for sb, age in ready.items() if age > time))
        if state in seen:
            t0, i0 = seen[state]
            return (time - t0) / (iteration - i0)
        seen[state] = time, iteration
        for stall, waits, claims in trace:
            time = max([time, *(ready.pop(s, 0) for s in waits)])
            for sb, name, _ in claims:
                ready[sb] = max(ready.get(sb, 0), time + table[name])
            time += stall
    raise AssertionError("trace did not repeat")


if __name__ == "__main__":
    unittest.main()
