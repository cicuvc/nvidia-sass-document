"""Query selected and allocated liveness, including backedges and splits."""
import json
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg


def kernel():
    return Kernel("live", (("out", 8),), {"ptr": Reg("R", 2), "a": Reg(), "b": Reg(), "s": Reg()},
                  (Block("entry", (
                      Inst("out", "LDC.64 $0,#param(out)", ("ptr",), remat=True),
                      Inst("a", "MOV32I $0,2", ("a",)),
                      Inst("b", "MOV32I $0,7", ("b",)),
                      Inst("add", "IADD $0,PT,$1,$2", ("s",), ("a", "b")),
                      Inst("store", "STG.E [$0],$1", uses=("ptr", "s"), effect="store"),
                      Inst("ret", "EXIT", effect="branch"),
                  )),))


def live(s, **query):
    response = s.dispatch({"op": "live", **query})
    assert response["ok"], response.get("error")
    return json.loads(json.dumps(response, allow_nan=False))


class Liveness(unittest.TestCase):
    def test_phases_and_local_free_ranges(self):
        s = Session(kernel(), pins={"ptr": 2, "a": 0, "b": 1, "s": 0},
                    max_regs=8, reserved={"R": [5, 7]})
        info = live(s, id="add")
        self.assertEqual(info["last_reads"], ["a", "b"])
        self.assertEqual(info["before"]["pressure"]["R"], 4)
        self.assertEqual(info["before"]["free"]["R"], [[4, 5], [6, 7]])
        self.assertEqual(info["after"]["free"]["R"], [[1, 2], [4, 5], [6, 7]])
        self.assertEqual(info["write"]["occupied"]["R"], [[0, 1], [2, 4]])
        self.assertEqual(info["regs"]["ptr"], {"file": "R", "base": 2, "width": 2, "pinned": True})
        self.assertEqual(live(s, peak="R")["peak"], 4)
        self.assertIsNone(live(s, peak="P")["id"])
        self.assertEqual(set(live(s, word="R0")["intervals"]), {"a", "s"})
        self.assertEqual(list(live(s, word="R3")["intervals"]), ["ptr"])
        self.assertTrue(live(s, word="R5")["reserved"])
        self.assertFalse(live(s, word="R10")["in_budget"])

    def test_backedge_and_destructive_update(self):
        k = Kernel("loop", (), {"x": Reg(), "guard": Reg("P")}, (
            Block("entry", (Inst("init", "MOV32I $0,0", ("x",)),), ("body",)),
            Block("body", (Inst("inc", "IADD $0,PT,$1,1", ("x",), ("x",)),
                           Inst("back", "@$0 BRA #label(body)", uses=("guard",), effect="branch")),
                  ("body", "tail")),
            Block("tail", (Inst("read", "MOV RZ,$0", uses=("x",)),
                           Inst("dead", "MOV32I $0,1", ("x",)),
                           Inst("ret", "EXIT", effect="branch")))))
        s = Session(k)
        ranges = live(s, reg="x")["intervals"]["x"]
        self.assertEqual([r["definition"] for r in ranges], ["init", None, "inc", None, "dead"])
        self.assertEqual(ranges[0]["live_to"], ["body"])
        self.assertEqual(ranges[1]["uses"], ["inc"])
        self.assertEqual(ranges[2]["live_to"], ["body", "tail"])
        self.assertEqual(ranges[3]["uses"], ["read"])
        self.assertTrue(ranges[4]["dead"])
        self.assertEqual(live(s, id="inc")["last_reads"], ["x"])
        self.assertEqual(live(s, id="dead")["dead_defs"], ["x"])
        self.assertEqual(live(s, peak="P")["peak"], 1)
        guard = live(s, reg="guard")["intervals"]["guard"]
        self.assertEqual(guard[1]["live_to"], ["body"])

    def test_tied_and_early_clobber(self):
        k = Kernel("early", (), {v: Reg() for v in "abc"}, (Block("entry", (
            Inst("tied", "IADD $0,PT,$1,$2", ("c",), ("a", "b"), effect="inline",
                 early=True, ties=((0, 0),)),
            Inst("ret", "EXIT", effect="branch"),
        )),))
        s = Session(k, pins={"c": 5})
        row = live(s, id="tied")
        self.assertEqual(row["before"]["values"], ["a", "b"])
        self.assertEqual(row["write"]["values"], ["b", "c"])
        self.assertEqual(row["after"]["values"], [])
        self.assertEqual(row["regs"]["a"]["base"], 5)
        self.assertTrue(row["regs"]["a"]["pinned"])

    def test_selected_names_and_spills(self):
        s = Session(kernel(), max_regs=3, spill=True)
        ptr = live(s, stage="selected", reg="ptr")["regs"]["ptr"]
        self.assertIsNone(ptr["base"])
        self.assertEqual(ptr["spill_offset"], -8)
        before = live(s, stage="selected", id="add")["before"]
        self.assertEqual(before["virtual_words"]["R"], 4)
        self.assertNotIn("free", before)
        self.assertEqual(live(s, id="add")["before"]["pressure"]["R"], 2)
        load = next(i for i in s.compiled.allocation.kernel.instructions if i.origin == "reload ptr")
        self.assertTrue(live(s, id=load.id)["pcs"])
        remat = Session(kernel(), max_regs=3, rematerialize=True)
        self.assertTrue(live(remat, stage="selected", reg="ptr")["regs"]["ptr"]["rematerialized"])

    def test_aliases_reserve_a_whole_tuple(self):
        k = Kernel("pack", (), {"a": Reg(), "b": Reg(), "p": Reg("R", 2)}, (Block("entry", (
            Inst("a", "MOV32I $0, 1", ("a",)),
            Inst("b", "MOV32I $0, 2", ("b",)),
            Inst("pack", "MOV ${0:0},$1; MOV ${0:1},$2", ("p",), ("a", "b"), early=True,
                 word_copies=((0, 0, 0, 0), (0, 1, 1, 0))),
            Inst("exit", "EXIT", effect="branch"),
        )),))
        s = Session(k)
        first = live(s, id="a")
        self.assertEqual(first["after"]["virtual_words"]["R"], 1)
        self.assertEqual(first["after"]["pressure"]["R"], 2)
        self.assertEqual(first["regs"]["a"]["word_alias"], ["p", 0])
        pack = live(s, id="pack")
        self.assertEqual(pack["pcs"], [])
        self.assertEqual(pack["write"]["pressure"]["R"], 2)
        self.assertEqual(pack["write"]["virtual_words"]["R"], 4)

    def test_randomized_peaks_match_allocator(self):
        rng = Random(992)
        for _ in range(12):
            regs = {v: Reg() for v in "abcdefg"}
            ops = tuple(Inst(str(n), "IADD $0,PT,$1,$2", (rng.choice(tuple(regs)),),
                             tuple(rng.choices(tuple(regs), k=2)), early=not rng.randrange(4))
                        for n in range(15))
            k = Kernel("random", (), regs, (Block("entry", ops + (Inst("ret", "EXIT", effect="branch"),)),))
            s = Session(k)
            maximum = 0
            for inst in k.instructions:
                r = live(s, id=inst.id)
                maximum = max(maximum, *(r[p]["pressure"]["R"] for p in ("before", "write", "after")))
            self.assertEqual(maximum, s.compiled.allocation.pressure["R"])

    def test_invalid_queries(self):
        s = Session(kernel())
        for q in [{}, {"reg": "bogus"}, {"reg": "a", "word": "R0"}, {"peak": "U"},
                  {"word": "P7"}, {"word": "RZ"}, {"id": "invalid"}, {"word": ["R0"]},
                  {"id": "a", "stage": False}, {"word": "R2", "stage": "selected"}]:
            self.assertEqual(s.dispatch({"op": "live", **q})["kind"], "invalid_edit")


if __name__ == "__main__":
    unittest.main()
