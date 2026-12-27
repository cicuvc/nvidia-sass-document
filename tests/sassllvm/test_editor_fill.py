"""Batched gap filling respects semantic and fixed-word precedences."""
from dataclasses import replace
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.editor_edits import Plan
from sassllvm.editor_search import fill_edits, hoist_edits
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import dependencies, validate_order


def example():
    return Kernel("gaps", (), {v: Reg() for v in "axuvyzt"}, (Block("entry", (
        Inst("a", "MOV32I $0,1", ("a",)),
        Inst("x", "IADD $0,PT,$1,2", ("x",), ("a",)),
        Inst("u", "MOV32I $0,3", ("u",)),
        Inst("v", "MOV32I $0,4", ("v",)),
        Inst("y", "IADD $0,PT,$1,5", ("y",), ("u",)),
        Inst("z", "IADD $0,PT,$1,$2", ("z",), ("y", "v")),
        Inst("t", "IADD $0,PT,$1,$2", ("t",), ("z", "x")),
        Inst("ret", "EXIT", effect="branch"),
    )),))


def moved(candidate):
    return [e["id"] for e in candidate["edits"]]


def spaced_load():
    regs = {v: Reg() for v in ("a", "b", "c", "off", "loaded", "out")}
    regs.update(ptr=Reg("R", 2), addr=Reg("R", 2))
    return Kernel("spaced", (), regs, (Block("entry", (
        Inst("a", "MOV32I $0,5", ("a",)),
        Inst("b", "IADD $0,PT,$1,2", ("b",), ("a",)),
        Inst("c", "IADD $0,PT,$1,2", ("c",), ("b",)),
        Inst("addr", "IMAD.WIDE.U32 $0,$1,4,$2", ("addr",), ("off", "ptr")),
        Inst("ld", "LDG.E $0,[$1]", ("loaded",), ("addr",), "load"),
        Inst("sum", "IADD $0,PT,$1,$2", ("out",), ("loaded", "c")),
        Inst("exit", "EXIT", effect="branch"),
    )),))


class Fill(unittest.TestCase):
    def test_hoist_target_and_predecessor(self):
        s = Session(example())
        query = {"op": "hoist", "id": "y", "depth": 2, "ids": []}
        batches = s.dispatch(query)["candidates"]
        self.assertEqual([(moved(t), t["edits"][0]["before"]) for t in batches],
                         [(["y"], "v"), (["u", "y"], "a"), (["u", "y"], "x")])
        self.assertTrue(all(t["ok"] and t["target"]["id"] == "y" for t in batches))
        self.assertEqual(s.dispatch(dict(query, depth=1))["available"], 1)
        self.assertEqual(s.dispatch(dict(query, offset=1, limit=1))["candidates"], batches[1:2])
        self.assertFalse(s.dispatch(dict(query, depth=0))["ok"])
        self.assertTrue(s.dispatch({"op": "apply", "base": s.revision,
                                    "edits": [{"op": "lock", "id": "u"}]})["ok"])
        self.assertEqual(s.dispatch(query)["available"], 1)
        self.assertEqual(s.dispatch(dict(query, id="u"))["available"], 0)

    def test_hoist_address_and_load_while_respecting_fixed_words(self):
        s = Session(spaced_load())
        query = dict(op="hoist", id="ld", depth=2, objective="cycles", scenario="cold",
                     scenarios={"cold": {"LDG": 80, "*": 8}})
        self.assertEqual(s.dispatch(dict(query, depth=1))["available"], 0)
        result = s.dispatch(query)
        best = result["candidates"][0]
        self.assertEqual(moved(best), ["addr", "ld"])
        self.assertLess(best["delta"]["target_issue"], 0)
        self.assertLess(result["candidate_cycles"][0], result["baseline_cycles"])
        pinned = Session(spaced_load(), pins={"a": 4, "loaded": 4})
        legal, = pinned.dispatch(query)["candidates"]
        self.assertEqual(legal["edits"][0]["before"], "c")
        self.assertTrue(pinned.dispatch({"op": "apply", "base": pinned.revision,
                                         "edits": legal["edits"]})["ok"])

    def test_independent_group_and_required_ancestors(self):
        s = Session(example())
        original = s.revision
        query = {"op": "fill", "before": "x", "ids": [], "compact": True}
        singles = s.dispatch(query)["candidates"]
        self.assertEqual([moved(t) for t in singles], [["u"], ["v"]])
        result = s.dispatch(dict(query, depth=4))
        self.assertEqual(s.revision, original)
        trials = result["candidates"]
        self.assertTrue(all(t["ok"] for t in trials))
        self.assertEqual([moved(t) for t in trials], [
            ["u"], ["v"], ["u", "v"], ["u", "y"], ["u", "v", "y"], ["u", "v", "y", "z"]])
        together = trials[2]
        self.assertEqual(together["delta"]["target_idle_before"], -2)
        self.assertEqual(together["delta"]["target_issue"], 0)
        accepted = s.dispatch({"op": "apply", "base": s.revision, "edits": together["edits"]})
        self.assertEqual(accepted["revision"], together["revision"])
        self.assertEqual(s.compiled.ids[:4], ("a", "u", "v", "x"))

    def test_page_and_locks(self):
        s = Session(example())
        query = {"op": "fill", "before": "x", "depth": 4}
        all_trials = s.dispatch(query)["candidates"]
        found, offset = [], 0
        while offset is not None:
            page = s.dispatch(dict(query, offset=offset, limit=2))
            self.assertEqual(page["offset"], offset)
            self.assertEqual(page["available"], len(all_trials))
            found.extend(page["candidates"])
            offset = page["next_offset"]
        self.assertEqual(found, all_trials)
        for invalid in ({"depth": 0}, {"depth": False}, {"depth": 1.5}, {"offset": True}, {"offset": -1}):
            self.assertEqual(s.dispatch(dict(query, **invalid))["kind"], "invalid_edit")
        self.assertTrue(s.dispatch({"op": "apply", "base": s.revision,
                                    "edits": [{"op": "lock", "id": "v"}]})["ok"])
        self.assertEqual([moved(t) for t in s.dispatch(query)["candidates"]], [["u"]])

    def test_random_predecessor_closures(self):
        rng = Random(5901)
        for _ in range(40):
            seq = tuple(Inst(str(n), "placeholder", (rng.choice("abcdxy"),),
                             tuple(rng.choices("abcdxy", k=rng.randrange(3))),
                             effect=rng.choice(("pure",) * 7 + ("load", "store", "fence")))
                        for n in range(30))
            b = Block("entry", seq)
            k = Kernel("closure", (), {v: Reg() for v in "abcdxy"}, (b,))
            locked = {str(rng.randrange(len(seq)))}
            plan = Plan(k, {}, {}, {}, {}, locked)
            edges = dependencies(b, locked)
            ancestors = {i.id: set() for i in seq}
            for i in seq:
                for e in edges:
                    if e.after == i.id:
                        ancestors[i.id].update(ancestors[e.before], {e.before})
            target = rng.randrange(10)
            prefix = {i.id for i in seq[:target]}
            for depth in (1, 2, 4, 8):
                expected = {i.id for i in seq[target + 1:] if str(target) not in ancestors[i.id]
                            and len(ancestors[i.id] - prefix) < depth}
                actual = set()
                for edits in fill_edits(plan, str(target), depth=depth):
                    self.assertLessEqual(len(edits), depth)
                    actual.add(edits[-1]["id"])
                    trial = list(seq)
                    for edit in edits:
                        inst = seq[int(edit["id"])]
                        trial.remove(inst)
                        trial.insert(trial.index(seq[target]), inst)
                    validate_order(k, replace(k, blocks=(replace(b, instructions=tuple(trial)),)), locked)
                self.assertEqual(actual, expected)

                src = rng.randrange(10, len(seq))
                closure = ancestors[str(src)]
                legal = {str(i): sorted((int(v) for v in closure if int(v) > i)) + [src]
                         for i in range(src) if str(i) not in closure}
                actual = {edits[0]["before"]: [int(e["id"]) for e in edits]
                          for edits in hoist_edits(plan, str(src), depth=depth)}
                self.assertEqual(actual, {i: group for i, group in legal.items() if len(group) <= depth})


if __name__ == "__main__":
    unittest.main()
