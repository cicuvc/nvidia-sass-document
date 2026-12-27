"""Agent-driven order changes within the full function's allocation and timing."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.editor_paths import path_changes
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel


def example():
    return Kernel("blocks", (), {v: Reg() for v in "abcdefghx"}, (
        Block("entry", (
            Inst("a", "MOV32I $0, 1", ("a",)),
            Inst("b", "IADD $0,PT,$1,1", ("b",), ("a",)),
            Inst("c", "MOV32I $0, 2", ("c",)),
            Inst("d", "IADD $0,PT,$1,2", ("d",), ("c",)),
            Inst("jump", "BRA #label(tail)", effect="branch"),
        ), ("tail",)),
        Block("tail", (
            Inst("e", "IADD $0,PT,$1,3", ("e",), ("b",)),
            Inst("f", "IADD $0,PT,$1,4", ("f",), ("e",)),
            Inst("g", "IADD $0,PT,$1,5", ("g",), ("d",)),
            Inst("h", "IADD $0,PT,$1,6", ("h",), ("g",)),
            Inst("x", "IADD $0,PT,$1,$2", ("x",), ("f", "h")),
            Inst("ret", "EXIT", effect="branch"),
        )),
    ))


def apply(s, *edits):
    return s.dispatch({"op": "apply", "base": s.revision, "edits": list(edits)})


def guarded_load():
    regs = {"ptr": Reg("R", 2), "p": Reg("P"), "a": Reg(), "x": Reg(), "c": Reg()}
    return Kernel("guarded", (), regs, (
        Block("entry", (Inst("skip", "@$0 BRA #label(done)", uses=("p",), effect="branch"),),
              ("done", "read")),
        Block("read", (
            Inst("ld", "LDG.E $0,[$1]", ("a",), ("ptr",), "load"),
            Inst("user", "IADD $0,PT,$1,1", ("x",), ("a",)),
            Inst("other", "MOV32I $0,1", ("c",)),
        ), ("done",)),
        Block("done", (Inst("ret", "EXIT", effect="branch"),)),
    ))


class BlockOrders(unittest.TestCase):
    def test_cache_distinct_permutations_after_validation(self):
        s = Session(example())
        as_order = [{"op": "order", "strategy": "default", "block": "entry"}]
        as_move = [{"op": "move", "id": "c", "before": "b"}]
        as_noop = [{"op": "move", "id": "b", "before": "c"}]
        with patch("sassllvm.editor.compile_kernel", wraps=compile_kernel) as compiler:
            reply = s.dispatch({"op": "preview", "candidates": [
                [], [{"op": "order", "strategy": "source"}], as_noop, as_order, as_move,
                [{"op": "move", "id": "b", "before": "a"}]]})
            plain, source, noop, ordered, moved, invalid = reply["candidates"]
            self.assertEqual([r["revision"] for r in (plain, source, noop)], [s.revision] * 3)
            self.assertEqual(ordered["revision"], moved["revision"])
            self.assertNotEqual(moved["revision"], s.revision)
            self.assertEqual(invalid["kind"], "order")
            self.assertEqual(apply(s, *as_move), moved)
            self.assertEqual(compiler.call_count, 1)
            self.assertEqual(s.dispatch({"op": "patch"})["patch"]["edits"], as_move)

    def test_partial_orders_and_patch(self):
        k = example()
        s = Session(k)
        before = s.revision
        edit = {"op": "order", "block": "tail"}
        first, = s.dispatch({"op": "preview", "candidates": [[edit]]})["candidates"]
        self.assertTrue(first["ok"], first.get("error"))
        self.assertEqual(s.revision, before)
        self.assertLess(first["delta"]["static_stall_sum"], 0)
        self.assertEqual(first, apply(s, edit))
        self.assertEqual(s.kernel.blocks[0], k.blocks[0])
        self.assertEqual(s.compiled.ids[5:9], ("e", "g", "f", "h"))
        old = s.kernel.blocks[1]
        second = apply(s, {"op": "order", "block": "entry"})
        self.assertLess(second["delta"]["static_stall_sum"], 0)
        self.assertEqual(s.kernel.blocks[1], old)
        self.assertEqual(s.compiled.ids[:4], ("a", "c", "b", "d"))
        replay = Session(k)
        result = replay.dispatch(s.dispatch({"op": "patch"})["patch"])
        self.assertEqual(result["revision"], s.revision)
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)

    def test_locks_and_validation(self):
        k = example()
        s = Session(k)
        result = apply(s, {"op": "lock", "id": "f"}, {"op": "order", "block": "tail"})
        self.assertTrue(result["ok"])
        self.assertEqual(s.kernel, k)
        before = s.revision
        for fields in ({"block": False}, {"block": None}, {"block": 0}, {"block": "missing"},
                       {"strategy": "source", "block": "unknown"},
                       {"strategy": "pressure", "pressure_file": []},
                       {"strategy": "default", "pressure_file": "R"}):
            bad = apply(s, {"op": "order", **fields})
            self.assertEqual(bad["kind"], "invalid_edit")
            self.assertEqual(s.revision, before)
        for file in ("R", "P", "UR"):
            trial = apply(s, {"op": "order", "strategy": "pressure", "pressure_file": file,
                              "block": "entry"})
            self.assertTrue(trial["ok"], trial.get("error"))
            self.assertEqual(s.kernel.blocks[1], k.blocks[1])

    def test_ranked_orders_report_focus_and_can_be_applied(self):
        k = example()
        s = Session(k)
        revision = s.revision
        query = {"op": "orders", "block": "tail", "ids": [], "focus": "f"}
        result = s.dispatch(query)
        self.assertEqual(s.revision, revision)
        self.assertEqual(result["objective"], "stalls")
        candidates = result["candidates"]
        self.assertEqual({c["edits"][0]["strategy"] for c in candidates},
                         {"default", "source", "pressure", "reuse"})
        costs = [c["summary"]["static_stall_sum"] for c in candidates]
        self.assertEqual(costs, sorted(costs))
        self.assertLess(costs[0], result["baseline"]["static_stall_sum"])
        best = candidates[0]
        self.assertEqual(best["changes"]["rows"], [])
        self.assertGreater(best["changes"]["row_count"], 0)
        self.assertEqual(best["target"]["id"], "f")
        for key in ("issue", "distance", "idle_before"):
            self.assertEqual(best["delta"]["target_" + key], best["target"][key] - best["target_before"][key])
        real = s.dispatch({"op": "apply", "base": s.revision, "edits": best["edits"],
                           "ids": [], "focus": "f"})
        self.assertEqual(real, best)
        self.assertEqual(s.kernel.blocks[0], k.blocks[0])

    def test_pressure_and_banks(self):
        k = Kernel("pressure", (), {v: Reg() for v in "abcdxyz"}, (Block("entry", (
            *(Inst(v, "MOV32I $0, 1", (v,)) for v in "abcd"),
            Inst("x", "IADD $0,PT,$1,$2", ("x",), ("a", "b")),
            Inst("y", "IADD $0,PT,$1,$2", ("y",), ("c", "d")),
            Inst("z", "IADD $0,PT,$1,$2", ("z",), ("x", "y")),
            Inst("ret", "EXIT", effect="branch"),
        )),))
        s = Session(k)
        result = s.dispatch({"op": "orders", "objective": "pressure", "pressure_file": "R"})
        best = result["candidates"][0]
        self.assertEqual(best["edits"][0]["pressure_file"], "R")
        self.assertEqual(best["delta"]["allocation"]["pressure"]["R"], -1)
        self.assertEqual(best["summary"]["allocation"]["pressure"]["R"], 3)
        trial = s.dispatch({"op": "preview", "objective": "pressure", "candidates": [
            [{"op": "move", "id": "z", "before": "a"}], [], best["edits"]]})
        self.assertEqual(trial["candidates"][0], best)
        self.assertEqual(trial["candidates"][-1]["kind"], "order")

        reads = tuple(Inst(str(n), "FFMA RZ,$0,$1,$2", uses=tuple(names))
                      for n, names in enumerate(("abc", "def", "abc", "def")))
        k = Kernel("banks", (), {v: Reg() for v in "abcdef"}, (Block("entry", (
            *reads, Inst("ret", "EXIT", effect="branch"),
        )),))
        s = Session(k, pins={v: n * 2 for n, v in enumerate(k.regs)})
        result = s.dispatch({"op": "orders", "objective": "banks", "compact": True})
        best = result["candidates"][0]
        self.assertLess(best["delta"]["banks"]["hot_conflicts"], 0)
        self.assertGreater(best["delta"]["reuse_marks"], 0)

    def test_invalid_search_options(self):
        s = Session(example())
        for fields in ({"objective": None}, {"objective": []}, {"pressure_file": "P"},
                       {"objective": "pressure", "pressure_file": ["R"]}, {"block": "unknown"}):
            self.assertEqual(s.dispatch({"op": "orders", **fields})["kind"], "invalid_edit")

    def test_rank_by_path_and_latency_scenario(self):
        s = Session(guarded_load())
        choices = [[], [{"op": "move", "id": "other", "before": "user"}],
                   [{"op": "insert", "before": "ld", "id": "probe", "sass": "NOP"}],
                   [{"op": "move", "id": "ld", "after": "user"}]]
        q = {"op": "preview", "objective": "cycles", "scenario": "cold", "path": 1,
             "scenarios": {"cold": {"*": 12, "LDG": 80}}, "candidates": choices,
             "compact": True, "ids": []}
        result = s.dispatch(q)
        self.assertTrue(result["ok"], result.get("error"))
        scores = result["candidate_cycles"]
        self.assertEqual(scores[:3], sorted(scores[:3]))
        self.assertLess(scores[0], result["baseline_cycles"])
        self.assertIsNone(scores[-1])
        best = result["candidates"][0]
        self.assertEqual(best["edits"], choices[1])
        self.assertEqual(result["candidates"][-1]["kind"], "order")
        differences = best["delta"]["paths"]
        self.assertEqual(differences[0]["scenarios"]["cold"], 0)
        self.assertEqual(differences[1]["scenarios"]["cold"], scores[0] - result["baseline_cycles"])
        bypass = s.dispatch(dict(q, path=0))
        self.assertEqual(len(set(bypass["candidate_cycles"][:-1])), 1)
        self.assertLess(bypass["baseline_cycles"], result["baseline_cycles"])
        apply_request = {"op": "apply", "base": s.revision, "edits": best["edits"],
                         "compact": True, "ids": [], "scenarios": q["scenarios"]}
        self.assertEqual(s.dispatch(apply_request), best)

    def test_scenario_errors_and_unmatched_traces(self):
        s = Session(guarded_load())
        q = {"op": "orders", "objective": "cycles", "scenario": "cold",
             "scenarios": {"cold": {"*": 12}}, "ids": []}
        for options in ({}, {"path": 1, "scenario": "not_supplied"}, {"path": 1, "scenario": None},
                        {"path": 1, "scenarios": {"cold": {}}}, {"path": True}, {"path": 2},
                        {"objective": "stalls", "path": 0}):
            self.assertEqual(s.dispatch(dict(q, **options))["kind"], "invalid_edit")
        paths = s.dispatch(dict(q, path=0))["baseline"]["paths"]
        a, b = path_changes(paths, list(reversed(paths)))
        self.assertEqual([a["after"], b["after"]], [1, 0])
        changes = path_changes(paths, paths[:1] * 2)
        self.assertTrue(all(c["before"] is None or c["after"] is None for c in changes))

    def test_rank_repeated_read_arm_in_loop(self):
        k = guarded_load()
        latch = Block("done", (Inst("backedge", "@$0 BRA #label(entry)", uses=("q",),
                                    effect="branch"),), ("entry", "ret"))
        tail = Block("ret", k.blocks[-1].instructions)
        s = Session(Kernel(k.name, (), {**k.regs, "q": Reg("P")}, (*k.blocks[:-1], latch, tail)))
        q = {"op": "orders", "objective": "cycles", "scenario": "cold",
             "scenarios": {"cold": {"*": 12, "LDG": 80}}, "compact": True, "ids": []}
        self.assertEqual(s.dispatch(q)["kind"], "invalid_edit")
        read = s.dispatch(dict(q, path=1))
        self.assertEqual(read["baseline"]["paths"][1]["iteration_pattern"], "repeat")
        self.assertLess(read["candidate_cycles"][0], read["baseline_cycles"])
        first = read["candidates"][0]
        self.assertEqual(first["delta"]["paths"][0]["scenarios"]["cold"], 0)
        skip = s.dispatch(dict(q, path=0))
        self.assertEqual(set(skip["candidate_cycles"]), {skip["baseline_cycles"]})
        self.assertEqual(apply(s, *first["edits"])["revision"], first["revision"])


if __name__ == "__main__":
    unittest.main()
