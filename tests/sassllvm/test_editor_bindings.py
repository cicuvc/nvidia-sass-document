"""Operand-local bindings, copies, hard constraints and transactional edits."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg


def bind(site, role, index, base):
    return {"op": "bind_operand", "id": site, "role": role, "index": index, "base": base}


def unbind(site, role, index):
    return {"op": "unbind_operand", "id": site, "role": role, "index": index}


def apply(s, *edits):
    return s.dispatch({"op": "apply", "base": s.revision, "edits": list(edits)})


def sample():
    return Kernel("binding", (), {v: Reg() for v in "abst"}, (Block("entry", (
        Inst("a", "MOV32I $0, 9", ("a",), remat=True),
        Inst("b", "MOV32I $0, 4", ("b",), remat=True),
        Inst("add", "IADD $0,PT,$1,$2", ("s",), ("a", "b"),
             alternatives=("IADD3 $0,$1,$2,RZ",)),
        Inst("sub", "IADD $0,PT,$1,-$2", ("t",), ("s", "a")),
        Inst("ret", "EXIT", effect="branch"),
    )),))


class Bindings(unittest.TestCase):
    def test_copy_a_fixed_input_without_releasing_it(self):
        k = replace(sample(), pins=(("b", 4),))
        s = Session(k)
        original = s.revision
        copy = dict(bind("add", "use", 1, 5), copy_pinned=True)
        result = apply(s, copy)
        self.assertTrue(result["ok"], result.get("error"))
        record, = result["operand_bindings"]
        self.assertEqual(record["pinned_words"], [4])
        self.assertEqual(record["words"], [5])
        self.assertEqual(s.pins, {"b": 4})
        self.assertIn("MOV R5, R4", s.compiled.sass)
        info = s.dispatch({"op": "live", "id": "add"})
        self.assertEqual(info["retained_uses"], ["b"])
        self.assertIn("b", info["last_reads"])
        self.assertIn("b", info["before"]["values"])
        self.assertNotIn("b", info["after"]["values"])
        self.assertFalse(apply(s, dict(copy, copy_pinned=False))["ok"])
        self.assertEqual(apply(s, unbind("add", "use", 1))["revision"], original)
        self.assertEqual(apply(s, dict(copy, base=4))["code"], "same-base")
        self.assertEqual(apply(s, dict(copy, index=0))["code"], "unpinned")
        for extra in ({"role": "def", "index": 0}, {"copy_pinned": 1}):
            self.assertEqual(apply(s, dict(copy, **extra))["kind"], "invalid_edit")
        self.assertEqual(s.revision, original)

        # Without the extra logical use another temporary could occupy
        # the original source after its earlier copy, before add issues.
        short = tuple(i for i in sample().instructions if i.id != "sub")
        s = Session(replace(sample(), blocks=(Block("entry", short),)), pins={"a": 4})
        seq = [dict(copy, index=0), bind("add", "use", 1, 4)]
        self.assertEqual(apply(s, *seq)["kind"], "live_conflict")
        self.assertEqual(s.operand_bindings, {})

    def test_copy_fixed_and_direct_operands_at_the_same_site(self):
        k = sample()
        seq = tuple(replace(i, text="IADD3 $0,$1,$2,$3", uses=("a", "a", "b"), alternatives=())
                    if i.id == "add" else i for i in k.instructions)
        k = replace(k, blocks=(replace(k.blocks[0], instructions=seq),), pins=(("a", 4), ("b", 6)))
        s = Session(k)
        edit = dict(bind("add", "use", 0, 5), copy_pinned=True)
        self.assertEqual(apply(s, dict(edit, base=6))["kind"], "live_conflict")
        trial = apply(s, edit, bind("add", "use", 1, 4))
        self.assertTrue(trial["ok"], trial.get("error"))
        self.assertIn(",R5,R4,R6", s.compiled.sass)
        self.assertEqual(s.dispatch({"op": "live", "id": "add"})["retained_uses"], [])
        self.assertEqual(apply(s, dict(edit, index=2))["kind"], "live_conflict")
        self.assertEqual(s.revision, trial["revision"])
        replay = Session(k)
        self.assertEqual(replay.dispatch(s.dispatch({"op": "patch"})["patch"])["revision"], s.revision)
        self.assertEqual(s.compiled.cubin, replay.compiled.cubin)

    def test_tune_pinned_sources_is_opt_in(self):
        s = Session(sample(), pins={"a": 4, "b": 6})
        query = {"op": "tune", "id": "add"}
        self.assertFalse(any("copy_pinned" in e for t in s.dispatch(query)["candidates"] for e in t["edits"]))
        self.assertEqual(s.dispatch(dict(query, copy_pinned=0))["kind"], "invalid_edit")
        trials = s.dispatch(dict(query, copy_pinned=True))["candidates"]
        copies = [t for t in trials if t["edits"][0].get("copy_pinned")]
        self.assertEqual({t["edits"][0]["index"] for t in copies}, {0, 1})
        for trial in copies:
            self.assertTrue(trial["ok"], trial.get("error"))
            self.assertLess(trial["delta"]["banks"]["hot_conflicts"], 0)

    def test_copy_cannot_relax_inline_ties_or_partial_updates(self):
        for effect, dst, ties, expected in (
                ("inline", "b", (), "fixed-inline"), ("pure", "b", ((0, 0),), "tied"),
                ("pure", "a", (), "partial")):
            k = Kernel("protected", (), {"a": Reg(), "b": Reg()}, (Block("entry", (
                Inst("in", "MOV32I $0,7", ("a",)),
                Inst("op", "IADD $0,PT,$1,1", (dst,), ("a",), effect=effect, ties=ties),
                Inst("ret", "EXIT", effect="branch"),
            )),), pins=(("a", 4),))
            s = Session(k)
            before = s.revision
            reply = apply(s, dict(bind("op", "use", 0, 5), copy_pinned=True))
            self.assertEqual(reply["code"], expected)
            self.assertEqual(s.revision, before)

    def test_preserve_live_source_and_replay(self):
        s = Session(sample())
        rev = s.revision
        edits = [bind("add", "use", 0, 12), bind("add", "use", 1, 13),
                 bind("add", "def", 0, 12), bind("sub", "use", 0, 7)]
        trial, = s.dispatch({"op": "preview", "candidates": [edits]})["candidates"]
        self.assertTrue(trial["ok"], trial.get("error"))
        self.assertEqual(s.revision, rev)
        self.assertEqual(s.operand_bindings, {})
        self.assertEqual(apply(s, *edits), trial)
        self.assertIn("IADD R12,PT,R12,R13", s.compiled.sass)
        self.assertNotEqual(s.compiled.allocation.bindings["a"], 12)
        self.assertEqual(s.kernel.instructions[2].uses, ("a", "b"))
        info = s.dispatch({"op": "inspect"})
        records = {(r["id"], r["role"], r["index"]): r for r in info["operand_bindings"]}
        first = records["add", "use", 0]
        self.assertEqual(first["words"], [12])
        self.assertTrue(first["copy_pcs"])
        allocated = s.dispatch({"op": "live", "id": "add"})
        self.assertTrue(allocated["regs"][first["value"]]["pinned"])
        self.assertIn("a", allocated["after"]["values"])
        self.assertEqual(s.dispatch({"op": "live", "id": "add", "stage": "selected"})["uses"],
                         ["a", "b"])
        self.assertTrue(apply(s, {"op": "select", "id": "add", "choice": 1},
                              {"op": "order", "strategy": "pressure"})["ok"])
        self.assertIn("IADD3 R12,R12,R13,RZ", s.compiled.sass)
        replay = Session(sample())
        self.assertEqual(replay.dispatch(s.dispatch({"op": "patch"})["patch"])["revision"], s.revision)
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)

    def test_copy_cycle_and_exhaustion(self):
        k = sample()
        s = Session(k)
        edits = [bind("a", "def", 0, 0), bind("b", "def", 0, 1),
                 bind("add", "use", 0, 1), bind("add", "use", 1, 0)]
        result = apply(s, *edits)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIn("IADD R", s.compiled.sass)
        self.assertIn(",PT,R1,R0", s.compiled.sass)
        self.assertTrue(any(record["copy_pcs"] for record in result["operand_bindings"]))
        self.assertGreaterEqual(s.compiled.allocation.usage["R"], 3)
        tiny = Session(k, max_regs=2)
        before = tiny.compiled.cubin
        self.assertEqual(apply(tiny, *edits)["kind"], "pressure")
        self.assertEqual(tiny.compiled.cubin, before)
        self.assertFalse(tiny.operand_bindings)

    def test_duplicate_sources_and_parallel_conflicts(self):
        k = sample()
        block, = k.blocks
        seq = tuple(replace(i, uses=("a", "a")) if i.id == "add" else i for i in k.instructions)
        repeated = Session(replace(k, blocks=(replace(block, instructions=seq),)))
        edits = [bind("add", "use", 0, 10), bind("add", "use", 1, 10)]
        dst, src = apply(repeated, *edits)["operand_bindings"]
        self.assertEqual(dst["value"], src["value"])
        self.assertEqual(dst["copy_pcs"], src["copy_pcs"])
        self.assertIn(",PT,R10,R10", repeated.compiled.sass)
        self.assertEqual(apply(Session(k), *edits)["kind"], "live_conflict")
        seq = tuple(replace(i, early=True) if i.id == "add" else i for i in k.instructions)
        early = Session(replace(k, blocks=(replace(block, instructions=seq),)))
        self.assertEqual(apply(early, edits[0], bind("add", "def", 0, 10))["kind"], "live_conflict")

    def test_tune_suggests_local_parity_alongside_existing_constraints(self):
        s = Session(sample(), pins={"b": 2}, bank_aware=False, reuse=False)
        self.assertTrue(apply(s, bind("sub", "use", 1, 4))["ok"])
        before = s.revision
        query = {"op": "tune", "id": "add"}
        trials = s.dispatch(query)["candidates"]
        self.assertEqual(s.revision, before)
        self.assertFalse(any(t["edits"][0]["op"] == "pin" for t in trials))
        local, = (t for t in trials if t["edits"][0]["op"] == "bind_operand")
        self.assertTrue(local["ok"], local.get("error"))
        self.assertEqual(local["edits"][0]["index"], 0)
        self.assertEqual(local["edits"][0]["base"] % 2, 1)
        self.assertLess(local["delta"]["banks"]["hot_conflicts"], 0)
        self.assertEqual(apply(s, *local["edits"])["revision"], local["revision"])
        self.assertEqual(s.pins, {"b": 2})
        self.assertEqual(s.operand_bindings["sub", "use", 1], 4)
        self.assertTrue(apply(s, unbind("add", "use", 0), {"op": "lock", "id": "add"})["ok"])
        self.assertFalse(any(t["edits"][0]["op"] == "bind_operand" for t in s.dispatch(query)["candidates"]))

    def test_predicate_and_uniform_group(self):
        k = Kernel("pred", (("out", 8),),
                   {"a": Reg(), "s": Reg(), "p": Reg("P"), "addr": Reg("R", 2), "d": Reg("UR", 2)},
                   (Block("entry", (
                       Inst("addr", "LDC.64 $0,#param(out)", ("addr",)),
                       Inst("desc", "LDCU.64 $0,#spec_const(SLOT_DEFAULT_CDESC)", ("d",)),
                       Inst("a", "MOV32I $0, 7", ("a",)),
                       Inst("cmp", "ISETP.LT.U32.AND $0,PT,$1,9,PT", ("p",), ("a",)),
                       Inst("sel", "SEL $0,$2,RZ,$1", ("s",), ("p", "a")),
                       Inst("store", "STG.E desc[$2][$1],$0", uses=("s", "addr", "d"), effect="store"),
                       Inst("ret", "EXIT", effect="branch"),
                   )),))
        s = Session(k)
        result = apply(s, bind("addr", "def", 0, 6), bind("desc", "def", 0, 2),
                       bind("cmp", "def", 0, 2), bind("sel", "use", 0, 4),
                       bind("store", "use", 1, 12), bind("store", "use", 2, 8))
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIn("PLOP3.LUT P4, P2", s.compiled.sass)
        self.assertIn("UMOV.64 {UR8,UR9}, {UR2,UR3}", s.compiled.sass)
        self.assertIn("STG.E desc[{UR8,UR9}][{R12,R13}]", s.compiled.sass)
        self.assertEqual(s.dispatch({"op": "check"})["operand_bindings"], result["operand_bindings"])
        bad = apply(s, unbind("store", "use", 1), bind("store", "use", 1, 11))
        self.assertEqual(bad["code"], "group")
        self.assertEqual(s.operand_bindings["store", "use", 1], 12)

    def test_hard_bindings_and_reserved_words(self):
        k = replace(sample(), pins=(("a", 4),), reserved=(("R", 7),))
        s = Session(k)
        conflict = apply(s, bind("add", "use", 0, 6))
        self.assertEqual((conflict["kind"], conflict["code"]), ("operand", "pinned"))
        same = apply(s, bind("add", "use", 0, 4))
        self.assertTrue(same["ok"])
        self.assertIsNone(same["operand_bindings"][0]["copy"])
        self.assertEqual(apply(s, bind("add", "def", 0, 7))["kind"], "allocation")
        self.assertEqual(apply(s, bind("add", "def", 0, 4))["kind"], "live_conflict")
        self.assertTrue(apply(s, bind("add", "use", 1, 10))["ok"])
        self.assertEqual(apply(s, {"op": "pin", "reg": "b", "base": 11})["code"], "pinned")

    def test_component_and_parallel_outputs(self):
        k = Kernel("parts", (("in0", 8),), {"src": Reg("R", 2), "a": Reg(),
                                            "b": Reg(), "x": Reg(), "y": Reg()},
                   (Block("entry", (
                       Inst("pair", "LDC.64 $0,#param(in0)", ("src",)),
                       Inst("extract", "MOV $0,${1:1}", ("a",), ("src",),
                            word_copies=((0, 0, 0, 1),)),
                       Inst("imm", "MOV32I $0, 7", ("b",)),
                       Inst("both", "MOV $0,$2; MOV $1,$3", ("x", "y"), ("a", "b"),
                            effect="inline", early=True),
                       Inst("ret", "EXIT", effect="branch"),
                   )),))
        s = Session(k)
        edits = [bind("extract", "use", 0, 8), bind("both", "use", 0, 1),
                 bind("both", "def", 0, 2), bind("both", "def", 1, 3)]
        trial = apply(s, *edits)
        self.assertTrue(trial["ok"], trial.get("error"))
        self.assertEqual(trial["operand_bindings"][0]["words"], [9])
        self.assertIn("MOV R2,R1", s.compiled.sass)
        self.assertIn("MOV R3,", s.compiled.sass)
        for words in (1, 3):
            conflict = apply(s, unbind("both", "def", 0), bind("both", "def", 0, words))
            self.assertEqual(conflict["kind"], "live_conflict")
            self.assertEqual(s.revision, trial["revision"])
        fixed = Session(replace(k, pins=(("b", 4),)))
        self.assertEqual(apply(fixed, edits[1])["code"], "fixed-inline")

    def test_order_does_not_move_a_local_copy_through_a_pin(self):
        k = Kernel("protected", (("in0", 8),), {"a": Reg("R", 2), "c": Reg(),
                                                "s": Reg(), "b": Reg(), "d": Reg()}, (
            Block("entry", (
                Inst("a", "LDC.64 $0,#param(in0)", ("a",)),
                Inst("c", "IADD $0,PT,${1:0},1", ("c",), ("a",)),
                Inst("b", "IADD $0,PT,$1,1", ("b",), ("s",)),
                Inst("d", "IADD $0,PT,$1,1", ("d",), ("b",)),
                Inst("ret", "EXIT", effect="branch"),
            )),
        ), pins=(("a", 4),))
        for role in ("def", "use"):
            s = Session(k)
            self.assertTrue(apply(s, bind("b", role, 0, 5))["ok"])
            edges = s.dispatch({"op": "inspect"})["blocks"][0]["fixed_dependencies"]
            self.assertIn({"before": "c", "after": "b", "kind": "WAR", "value": "R5"}, edges)
            moves = s.dispatch({"op": "fill", "before": "c"})
            self.assertFalse(any(t["edits"][0]["id"] == "b" for t in moves["candidates"]))
            invalid = apply(s, {"op": "move", "id": "b", "before": "c"})
            self.assertEqual(invalid["kind"], "live_conflict")
            for order in s.dispatch({"op": "orders"})["candidates"]:
                self.assertTrue(order["ok"], order.get("error"))
            ordered = apply(s, {"op": "order"})
            self.assertTrue(ordered["ok"], ordered.get("error"))
            self.assertEqual(s.kernel, k)
            self.assertTrue(apply(s, unbind("b", role, 0), {"op": "order"})["ok"])
            self.assertNotEqual(s.kernel, k)

    def test_unsafe_operands(self):
        for role, code, inst in [
                ("use", "tied", Inst("x", "IADD $0,PT,$1,1", ("b",), ("a",), ties=((0, 0),))),
                ("def", "partial", Inst("x", "IADD $0,PT,$1,1", ("a",), ("a",))),
                ("def", "conditional", Inst("x", "@$1 MOV $0,$2", ("b",), ("guard", "a"))),
                ("use", "unused", Inst("x", "NOP", uses=("a",)))]:
            k = Kernel("bad", (), {"a": Reg(), "b": Reg(), "guard": Reg("P")},
                       (Block("entry", (inst, Inst("ret", "EXIT", effect="branch"))),))
            s = Session(k)
            rejected = apply(s, bind("x", role, 0, 8))
            self.assertEqual(rejected["code"], code)
            self.assertFalse(s.operand_bindings)
        partial = Kernel("partial", (), {"pair": Reg("R", 2)}, (Block("entry", (
            Inst("one", "MOV32I ${0:0}, 1", ("pair",)), Inst("ret", "EXIT", effect="branch"),
        )),))
        self.assertEqual(apply(Session(partial), bind("one", "def", 0, 4))["code"], "partial")

    def test_lock_unbind_and_validation(self):
        s = Session(sample())
        original = s.revision
        edit = bind("add", "use", 0, 8)
        self.assertTrue(apply(s, edit, {"op": "lock", "id": "add"})["ok"])
        self.assertFalse(apply(s, unbind("add", "use", 0))["ok"])
        self.assertTrue(apply(s, {"op": "unlock", "id": "add"})["ok"])
        self.assertFalse(apply(s, dict(edit, base=12))["ok"])
        self.assertEqual(apply(s, {"op": "rewrite", "id": "add",
                                   "sass": "IADD3 $0,$1,$2,RZ"})["code"], "sequence")
        self.assertEqual(apply(s, unbind("add", "use", 0))["revision"], original)
        for bad in [dict(edit, index=False), dict(edit, role=[]), dict(edit, base=-1),
                    dict(edit, id="unknown"), dict(edit, role="read"), unbind("add", "use", 0)]:
            self.assertEqual(apply(s, bad)["kind"], "invalid_edit")
        self.assertEqual(apply(s, dict(edit, index=4))["code"], "index")
        self.assertEqual(s.revision, original)


if __name__ == "__main__":
    unittest.main()
