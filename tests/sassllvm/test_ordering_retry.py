"""Allocation-aware ordering retries occur only at the start of a session."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.__main__ import _parser
from sassllvm.allocation import LiveConflict, RegisterPressureError
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering_retry import compile_ordered


def crowded(fence=False):
    return Kernel("crowded", (("out", 8),), {"ptr": Reg("R", 2), "a": Reg(), "b": Reg(), "s": Reg()},
                  (Block("entry", (
                      Inst("out", "LDC.64 $0,#param(out)", ("ptr",), remat=True),
                      *((Inst("barrier", "NOP", effect="inline"),) if fence else ()),
                      Inst("a", "MOV32I $0,2", ("a",)),
                      Inst("b", "MOV32I $0,7", ("b",)),
                      Inst("add", "IADD $0,PT,$1,$2", ("s",), ("a", "b")),
                      Inst("store", "STG.E [$0],$1", uses=("ptr", "s"), effect="store"),
                      Inst("ret", "EXIT", effect="branch"),
                  )),))


def predicates(fence=False):
    names = tuple(f"p{i}" for i in range(8))
    regs = {"x": Reg(), **dict.fromkeys(names, Reg("P"))}
    body = (
        Inst("init", "MOV32I $0,1", ("x",)),
        *(Inst(p, f"ISETP.EQ.AND $0,PT,$1,{n},PT", (p,), ("x",)) for n, p in enumerate(names)),
        *((Inst("barrier", "NOP", effect="inline"),) if fence else ()),
        *(Inst(f"use_{p}", "SEL RZ,RZ,1,!$0", (), (p,)) for p in names),
        Inst("exit", "EXIT", effect="branch"),
    )
    return Kernel("crowded_predicates", (), regs, (Block("entry", body),))


class Retry(unittest.TestCase):
    def test_one_shot_constraints_survive_every_attempt(self):
        for fence in (False, True):
            options = dict(max_regs=4, order_strategy="source", pressure_retry=True, spill=True)
            k = crowded(fence)
            _, expected = compile_ordered(k, reserved={"R": (0,)}, **options)
            _, actual = compile_ordered(k, reserved={"R": iter((0,))}, **options)
            self.assertEqual(actual.cubin, expected.cubin)
            self.assertEqual(actual.ordering, expected.ordering)
            self.assertEqual(bool(actual.allocation.spills), fence)
            for name, base in actual.allocation.bindings.items():
                if actual.allocation.kernel.regs[name].file == "R":
                    self.assertNotEqual(base, 0)
        _, pinned = compile_ordered(crowded(), pins=iter((("a", 12),)))
        self.assertEqual(pinned.allocation.bindings["a"], 12)

    def test_predicate_relief_after_order_attempts(self):
        k = predicates()
        direct = Session(k)
        self.assertTrue(direct.compiled.allocation.predicate_spills)
        self.assertEqual(direct.compiled.allocation.frame_size, 0)
        self.assertTrue(direct.dispatch({"op": "inspect"})["options"]["spill_predicates"])
        with self.assertRaises(RegisterPressureError):
            Session(k, spill=True, spill_predicates=False)
        retry = Session(k, pressure_retry=True)
        self.assertFalse(retry.compiled.allocation.predicate_spills)
        attempts = retry.compiled.ordering["attempts"]
        self.assertEqual(attempts[0]["file"], "P")
        self.assertTrue(all(not a["allow_splitting"] for a in attempts))
        blocked = Session(predicates(fence=True), pressure_retry=True)
        attempts = blocked.compiled.ordering["attempts"]
        self.assertTrue(attempts[-1]["allow_splitting"])
        self.assertGreater(attempts[-1]["predicate_spills"], 0)
        self.assertFalse(blocked.compiled.allocation.spills)
        self.assertTrue(all(not a["allow_splitting"] for a in attempts[:-1]))
        with self.assertRaises(RegisterPressureError):
            compile_ordered(predicates(fence=True), pressure_retry=True, spill_predicates=False)

    def test_predicate_options_replay(self):
        k = predicates()
        s = Session(k)
        disable = {"op": "options", "spill_predicates": False}
        reorder = {"op": "order", "strategy": "pressure", "pressure_file": "P"}
        bad, good = s.dispatch({"op": "preview", "candidates": [[disable], [disable, reorder]]})["candidates"]
        self.assertEqual((bad["kind"], bad["file"]), ("pressure", "P"))
        self.assertTrue(good["ok"], good.get("error"))
        self.assertLess(good["delta"]["allocation"]["predicate_spill_count"], 0)
        self.assertEqual(good["delta"]["allocation"]["frame_size"], 0)
        applied = s.dispatch({"op": "apply", "base": s.revision, "edits": good["edits"]})
        self.assertEqual(applied["revision"], good["revision"])
        self.assertFalse(s.dispatch({"op": "inspect"})["options"]["spill_predicates"])
        replay = Session(k)
        self.assertTrue(replay.dispatch(s.dispatch({"op": "patch"})["patch"])["ok"])
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)
        with self.assertRaises(ValueError):
            Session(k, spill_predicates=1)

    def test_no_split_before_reordering(self):
        k = crowded()
        with self.assertRaises(RegisterPressureError):
            Session(k, max_regs=3)
        self.assertTrue(Session(k, max_regs=3, spill=True).compiled.allocation.spills)
        for options in ({}, {"spill": True}, {"rematerialize": True, "spill": True}):
            s = Session(k, max_regs=3, pressure_retry=True, **options)
            a = s.compiled.allocation
            self.assertFalse(a.spills or a.rematerialized)
            self.assertEqual(a.pressure["R"], 3)
            self.assertEqual(s.compiled.ordering["selected"], "pressure")
            info = s.dispatch({"op": "inspect"})["initial_ordering"]
            self.assertEqual([p["status"] for p in info["attempts"]], ["pressure", "accepted"])
            self.assertEqual(info["attempts"][0]["file"], "R")
            self.assertFalse(any(p["allow_splitting"] for p in info["attempts"]))

    def test_preserve_explicit_edit_order(self):
        s = Session(crowded(), max_regs=3, pressure_retry=True)
        revision = s.revision
        move = {"op": "move", "id": "out", "before": "a"}
        result = s.dispatch({"op": "apply", "base": revision, "edits": [move]})
        self.assertEqual(result["kind"], "pressure")
        self.assertEqual(s.revision, revision)
        options = {"op": "options", "rematerialize": True}
        accepted = s.dispatch({"op": "apply", "base": revision, "edits": [move, options]})
        self.assertTrue(accepted["ok"], accepted.get("error"))
        self.assertEqual(s.kernel.instructions[0].id, "out")
        self.assertEqual(s.compiled.allocation.rematerialized, ("ptr",))
        self.assertEqual(s.dispatch({"op": "inspect"})["initial_ordering"]["selected"], "pressure")

    def test_exhaustion_then_splitting(self):
        k = crowded(fence=True)
        with self.assertRaises(RegisterPressureError):
            compile_ordered(k, max_regs=3, pressure_retry=True)
        selected, image = compile_ordered(k, max_regs=3, pressure_retry=True, spill=True)
        self.assertTrue(image.allocation.spills)
        self.assertEqual(selected.instructions[1].id, "barrier")
        attempts = image.ordering["attempts"]
        self.assertTrue(attempts[-1]["allow_splitting"])
        self.assertTrue(all(item["status"] == "pressure" for item in attempts[:-1]))

    def test_initial_strategy_and_hard_constraints(self):
        k = crowded()
        s = Session(k, max_regs=3, order_strategy="pressure", pins={"ptr": 0, "s": 2})
        self.assertEqual(s.compiled.allocation.bindings["ptr"], 0)
        self.assertEqual(s.compiled.ordering["requested"], "pressure")
        self.assertEqual(len(s.compiled.ordering["attempts"]), 1)
        with self.assertRaises(LiveConflict):
            Session(k, pins={"a": 1, "b": 1}, pressure_retry=True)
        with self.assertRaises(ValueError):
            Session(k, pressure_retry=1)
        failed = s.dispatch({"op": "preview",
                             "candidates": [[{"op": "order", "strategy": "invalid"}]]})
        self.assertEqual(failed["candidates"][0]["kind"], "invalid_edit")

    def test_cli_alias(self):
        parser = _parser()
        self.assertEqual(parser.parse_args(["a.ll"]).order, "default")
        self.assertEqual(parser.parse_args(["a.ll", "--no-order"]).order, "source")
        args = parser.parse_args(["a.ll", "--pressure-retry", "--order", "reuse"])
        self.assertEqual(args.order, "reuse")
        self.assertTrue(args.pressure_retry)


if __name__ == "__main__":
    unittest.main()
