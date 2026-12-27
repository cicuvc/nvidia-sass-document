"""Agent transactions at the selected instruction boundary. No GPU needed."""
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel
from sassllvm.reuse import ReuseError


def add_kernel(value=5):
    return Kernel(
        "add_kernel", (("out", 8),),
        {"ptr": Reg("R", 2), "a": Reg(), "b": Reg(), "s": Reg()},
        (Block("entry", (
            Inst("a", f"MOV32I $0,{value}", ("a",)),
            Inst("b", "MOV32I $0,7", ("b",)),
            Inst("add", "IADD $0,PT,$1,$2", ("s",), ("a", "b"),
                 alternatives=("IADD3 $0,$1,$2,RZ",)),
            Inst("out", "LDC.64 $0,#param(out)", ("ptr",)),
            Inst("st", "STG.E [$0],$1", (), ("ptr", "s"), "store"),
            Inst("ret", "EXIT", effect="branch"),
        )),))


def ffma_kernel():
    return Kernel(
        "ffma", (), {v: Reg() for v in "abcxy"},
        (Block("entry", (
            Inst("a", "MOV32I $0,1", ("a",)),
            Inst("b", "MOV32I $0,2", ("b",)),
            Inst("c", "MOV32I $0,3", ("c",)),
            Inst("x", "FFMA $0,$1,$2,$3", ("x",), ("a", "b", "c")),
            Inst("y", "FFMA $0,$1,$2,$3", ("y",), ("a", "b", "c")),
            Inst("ret", "EXIT", effect="branch"),
        )),))


def apply(session, *edits):
    return session.dispatch({"op": "apply", "base": session.revision, "edits": list(edits)})


class Editor(unittest.TestCase):
    def setUp(self):
        self.s = Session(add_kernel())

    def test_inspect_check(self):
        s = self.s
        data = json.loads(json.dumps(s.dispatch({"op": "inspect"})))
        self.assertEqual(data["instructions"][2]["id"], "add")
        self.assertEqual(data["instructions"][2]["choices"][1], "IADD3 $0,$1,$2,RZ")
        self.assertEqual(data["regs"]["ptr"]["width"], 2)
        check = s.dispatch({"op": "check", "scenarios": {"toy": {"*": 8}}})
        self.assertTrue(check["verified"])
        self.assertEqual(check["revision"], data["revision"])
        self.assertIn("IADD ", check["rows"][2]["sass"])
        self.assertEqual(check["rows"][2]["id"], "add")
        self.assertGreater(check["paths"][0]["scenarios"]["toy"]["cycles"], 8)
        json.dumps(check, allow_nan=False)

    def test_preview_apply_and_stale_revision(self):
        s = self.s
        revision, cubin = s.revision, s.compiled.cubin
        edits = [{"op": "move", "id": "out", "before": "add"},
                 {"op": "select", "id": "add", "choice": 1},
                 {"op": "pin", "reg": "ptr", "base": 12}]
        rejected = [{"op": "move", "id": "add", "before": "a"}]
        preview = s.dispatch({"op": "preview", "base": revision, "candidates": [edits, rejected]})
        self.assertTrue(preview["ok"], preview)
        one, two = preview["candidates"]
        self.assertTrue(one["ok"], one)
        self.assertEqual(two["kind"], "order")
        self.assertEqual(two["edge"]["value"], "a")
        self.assertEqual(s.revision, revision)
        self.assertEqual(s.compiled.cubin, cubin)
        result = apply(s, *edits)
        self.assertEqual(result, one)
        self.assertIn("LDC.64 {R12,R13}", s.compiled.sass)
        self.assertIn("IADD3 ", s.compiled.sass)
        self.assertEqual(result["changes"]["bindings"]["ptr"]["after"], 12)
        self.assertNotEqual(revision, result["revision"])
        self.assertNotEqual(s.compiled.cubin, cubin)
        stale = s.dispatch({"op": "apply", "base": revision, "edits": edits})
        self.assertEqual(stale["kind"], "stale_revision")
        self.assertEqual(stale["revision"], result["revision"])

    def test_recent_preview_reuses_image_and_updates_scenarios(self):
        s = self.s
        edits = [{"op": "select", "id": "add", "choice": 1}]
        scenarios = {"example": {"*": 8}}
        request = {"op": "preview", "candidates": [edits], "scenarios": scenarios}
        with patch("sassllvm.editor.compile_kernel", wraps=compile_kernel) as compiler:
            first = s.dispatch(request)["candidates"][0]
            cost = first["summary"]["paths"][0]["scenarios"]["example"]["cycles"]
            first["summary"]["paths"].clear()
            second = s.dispatch(dict(request, ids=[]))["candidates"][0]
            self.assertEqual(second["revision"], first["revision"])
            self.assertEqual(second["changes"]["rows"], [])
            self.assertTrue(second["summary"]["paths"])
            scenarios["example"]["*"] = 125
            result = s.dispatch({"op": "apply", "edits": edits, "base": s.revision,
                                 "scenarios": scenarios})
            self.assertEqual(result["revision"], first["revision"])
            self.assertGreater(result["summary"]["paths"][0]["scenarios"]["example"]["cycles"], cost)
            self.assertTrue(result["changes"]["rows"])
            self.assertEqual(compiler.call_count, 1)
            # The same edit on a new base is a new query.
            self.assertEqual(s.dispatch(request)["candidates"][0]["changes"]["rows"], [])
            self.assertEqual(compiler.call_count, 2)

    def test_cache_eviction_and_malformed_edit(self):
        s = self.s
        edits = [[{"op": "reserve", "file": "R", "words": [i]}] for i in range(20, 30)]
        with patch("sassllvm.editor.compile_kernel", wraps=compile_kernel) as compiler:
            original = s.dispatch({"op": "preview", "candidates": edits})["candidates"]
            self.assertTrue(all(c["ok"] for c in original))
            self.assertEqual(compiler.call_count, 10)
            # Python tuple and list serialize alike. Reject the malformed
            # edit even with a matching list-valued entry in the cache.
            bad = dict(edits[-1][0], words=(29,))
            self.assertEqual(apply(s, bad)["kind"], "invalid_edit")
            latest = s.dispatch({"op": "preview", "candidates": [edits[-1]]})["candidates"][0]
            self.assertEqual(latest, original[-1])
            self.assertEqual(compiler.call_count, 10)
            self.assertEqual(apply(s, *edits[0]), original[0])
            self.assertEqual(compiler.call_count, 11)

    def test_filter_keeps_full_kernel_measures(self):
        s = self.s
        check = s.dispatch({"op": "check", "ids": ["add"]})
        self.assertEqual([r["id"] for r in check["rows"]], ["add"])
        self.assertEqual(check["row_count"], len(s.compiled.ids))
        self.assertEqual(check["static_stall_sum"], s.dispatch({"op": "check"})["static_stall_sum"])
        edits = [{"op": "select", "id": "add", "choice": 1}]
        trials = s.dispatch({"op": "preview", "ids": [], "candidates": [edits]})
        detail = trials["candidates"][0]["changes"]
        self.assertGreater(detail["row_count"], 0)
        self.assertEqual(detail["rows"], [])
        rev = s.revision
        self.assertFalse(s.dispatch({"op": "apply", "base": rev, "edits": edits, "ids": "add"})["ok"])
        self.assertEqual(s.revision, rev)

    def test_group_move_only_validates_final_order(self):
        s = self.s
        result = apply(s, {"op": "move", "id": "a", "after": "add"},
                       {"op": "move", "id": "add", "after": "a"})
        self.assertTrue(result["ok"], result)
        self.assertEqual([i.id for i in s.kernel.instructions][:3], ["b", "a", "add"])

    def test_rollback_and_live_conflict(self):
        s, rev = self.s, self.s.revision
        failed = apply(s, {"op": "select", "id": "add", "choice": 1},
                       {"op": "pin", "reg": "a", "base": 0},
                       {"op": "pin", "reg": "b", "base": 0})
        self.assertEqual(failed["kind"], "live_conflict")
        self.assertEqual(set(failed["values"]), {"a", "b"})
        self.assertEqual(s.revision, rev)
        self.assertEqual(s.pins, {})
        self.assertNotIn("IADD3", s.compiled.sass)
        align = apply(s, {"op": "pin", "reg": "ptr", "base": 7})
        self.assertEqual(align["kind"], "allocation")
        self.assertEqual(s.dispatch({"op": "patch"})["patch"]["edits"], [])

    def test_locked_bindings_and_order(self):
        s = Session(add_kernel(), pins={"ptr": 6}, reserved={"R": (4, 5)})
        self.assertTrue(apply(s, {"op": "lock", "id": "add"},
                             {"op": "reserve", "file": "R", "words": [0, 1]})["ok"])
        rev = s.revision
        for edit in [{"op": "move", "id": "out", "before": "a"},
                     {"op": "select", "id": "add", "choice": 1},
                     {"op": "move", "id": "add", "before": "out"},
                     {"op": "unpin", "reg": "ptr"},
                     {"op": "release", "file": "R", "words": [4]},
                     {"op": "pin", "reg": "ptr", "base": 10}]:
            self.assertFalse(apply(s, edit)["ok"], edit)
            self.assertEqual(s.revision, rev)
        self.assertTrue(apply(s, {"op": "order"})["ok"])
        self.assertEqual(s.kernel.instructions[2].id, "add")
        self.assertTrue(apply(s, {"op": "unlock", "id": "add"},
                             {"op": "release", "file": "R", "words": [0, 1]},
                             {"op": "pin", "reg": "a", "base": 1})["ok"])
        self.assertTrue(apply(s, {"op": "unpin", "reg": "a"})["ok"])
        self.assertEqual(s.pins, {"ptr": 6})
        self.assertEqual(s.reserved, {"R": (4, 5)})

    def test_llvm_constraints_are_immutable(self):
        kernel = replace(add_kernel(), pins=(("ptr", 12),), reserved=(("R", 4),),
                         aliases=(("ptr", "output_pointer"),))
        s = Session(kernel, pins={"a": 0}, reserved={"R": (5,)})
        info = s.dispatch({"op": "inspect"})
        self.assertEqual(info["hard_pins"], {"ptr": 12, "a": 0})
        self.assertEqual(list(info["hard_reserved"]["R"]), [4, 5])
        self.assertEqual(info["aliases"]["ptr"], "output_pointer")
        self.assertFalse(apply(s, {"op": "unpin", "reg": "ptr"})["ok"])
        self.assertFalse(apply(s, {"op": "release", "file": "R", "words": [4]})["ok"])
        with self.assertRaisesRegex(ValueError, "LLVM binding"):
            Session(kernel, pins={"ptr": 16})

    def test_patch_is_portable_and_rejects_changed_source(self):
        s = self.s
        self.assertTrue(apply(s, {"op": "move", "id": "out", "before": "a"},
                             {"op": "lock", "id": "out"})["ok"])
        self.assertTrue(apply(s, {"op": "select", "id": "add", "choice": 1})["ok"])
        patch = s.dispatch({"op": "patch"})["patch"]
        fresh = Session(add_kernel())
        replay = fresh.dispatch(json.loads(json.dumps(patch)))
        self.assertEqual(replay["revision"], s.revision)
        self.assertEqual(fresh.compiled.cubin, s.compiled.cubin)
        changed = Session(add_kernel(value=6))
        self.assertEqual(changed.dispatch(patch)["kind"], "stale_revision")
        patch["edits"].clear()
        self.assertEqual(len(s.dispatch({"op": "patch"})["patch"]["edits"]), 3)

    def test_competing_clients(self):
        s = self.s
        s.kernel.regs.clear()
        s.dispatch({"op": "inspect"})["allocation"]["bindings"].clear()
        rev = s.revision
        requests = [{"op": "apply", "base": rev, "edits": [{"op": "lock", "id": site}]}
                    for site in ("a", "b", "out")]
        with ThreadPoolExecutor(max_workers=3) as pool:
            replies = list(pool.map(s.dispatch, requests))
        self.assertEqual(sum(r["ok"] for r in replies), 1)
        self.assertEqual(sum(r.get("kind") == "stale_revision" for r in replies), 2)
        self.assertEqual(len(s.dispatch({"op": "inspect"})["locked"]), 1)

    def test_fill_filters_semantic_dependences(self):
        s, rev = self.s, self.s.revision
        fill = s.dispatch({"op": "fill", "before": "add"})
        self.assertEqual(fill["target"]["id"], "add")
        self.assertEqual(fill["available"], 1)
        one, = fill["candidates"]
        self.assertTrue(one["ok"], one)
        self.assertEqual(one["edits"], [{"op": "move", "id": "out", "before": "add"}])
        self.assertEqual(one["target"]["id"], "add")
        self.assertLess(one["target"]["idle_before"], fill["target"]["idle_before"])
        self.assertEqual(s.revision, rev)

    def test_reuse_option_and_rows(self):
        s = Session(ffma_kernel(), reuse=False)
        result = apply(s, {"op": "options", "reuse": True})
        self.assertTrue(result["ok"], result)
        self.assertGreater(result["delta"]["reuse_marks"], 0)
        self.assertLess(result["delta"]["banks"]["hot_conflicts"], 0)
        x = next(c for c in result["changes"]["rows"] if c["id"] == "x")
        self.assertEqual(x["before"]["reuse"], [])
        self.assertEqual(x["after"]["reuse"], ["Ra", "Rb", "Rc"])

    def test_require_reuse_edits_and_rollback(self):
        for mode in ("default", "tuned"):
            s = Session(ffma_kernel(), reuse=False, schedule_mode=mode)
            original = s.revision
            info = s.dispatch({"op": "check", "ids": ["x"]})["rows"][0]["reuse_info"]
            self.assertEqual(info["Ra"]["kind"], "candidate")
            self.assertEqual(info["Ra"]["consumer"]["id"], "y")
            require = {"op": "require_reuse", "id": "x", "slots": ["Rc", "Ra"]}
            trial, unsupported, missing = s.dispatch({"op": "preview", "candidates": [
                [require], [dict(require, id="a")], [dict(require, part=1)]]})["candidates"]
            self.assertEqual(s.revision, original)
            self.assertEqual(unsupported["code"], "unsupported-slot")
            self.assertEqual(missing["code"], "missing-part")
            self.assertEqual(apply(s, require), trial)
            self.assertEqual(s.required_reuse, {("x", 0): ("Ra", "Rc")})
            report = s.dispatch({"op": "check"})
            x, y = report["rows"][3:5]
            self.assertEqual(x["reuse"], ["Ra", "Rc"])
            self.assertEqual(x["reuse_info"]["Ra"]["kind"], "required")
            self.assertEqual(x["reuse_info"]["Rc"]["consumer"]["pc"], y["pc"])
            self.assertEqual(len(y["banks"]["reused"]), 2)
            self.assertEqual(s.compiled.machine.required_reuse, {(3, "Ra"), (3, "Rc")})
            failed = apply(s, {"op": "move", "id": "y", "before": "x"})
            self.assertEqual(failed["kind"], "reuse")
            self.assertEqual(failed["producer"], "x")
            self.assertEqual(failed["part"], 0)
            self.assertEqual(failed["slot"], "Ra")
            self.assertEqual(s.revision, trial["revision"])
            self.assertTrue(apply(s, dict(require, op="release_reuse", slots=["Ra"]))["ok"])
            self.assertEqual(s.required_reuse, {("x", 0): ("Rc",)})
            replay = Session(ffma_kernel(), reuse=False, schedule_mode=mode)
            self.assertTrue(replay.dispatch(s.dispatch({"op": "patch"})["patch"])["ok"])
            self.assertEqual(replay.revision, s.revision)
            self.assertEqual(replay.compiled.cubin, s.compiled.cubin)
            self.assertEqual(apply(s, dict(require, op="release_reuse", slots=["Rc"]))["revision"],
                             original)

    def test_reuse_on_expanded_instruction_and_immutable_base(self):
        k = ffma_kernel()
        seq = tuple(replace(i, text="NOP; " + i.text) if i.id == "x" else i for i in k.instructions)
        k = replace(k, blocks=(Block("entry", seq),))
        required = {("x", 1): ["Rb"]}
        s = Session(k, required_reuse=required, reuse=False)
        required[("x", 1)].clear()
        s.required_reuse.clear()
        self.assertEqual(s.required_reuse, {("x", 1): ("Rb",)})
        self.assertEqual(s.compiled.machine.required_reuse, {(4, "Rb")})
        self.assertEqual(s.dispatch({"op": "inspect"})["hard_required_reuse"],
                         [{"id": "x", "part": 1, "slots": ["Rb"]}])
        self.assertFalse(apply(s, {"op": "release_reuse", "id": "x", "part": 1, "slots": ["Rb"]})["ok"])
        self.assertTrue(apply(s, {"op": "insert", "id": "pad", "before": "a", "sass": "NOP"})["ok"])
        self.assertEqual(s.compiled.machine.required_reuse, {(5, "Rb")})
        self.assertEqual(s.compiled.machine.instructions[5].reuse_slots, ("Rb",))
        other = Session(k, reuse=True)
        self.assertNotEqual(other.revision, Session(k, required_reuse={("x", 1): "Rb"}).revision)
        with self.assertRaisesRegex(ReuseError, "unsupported-slot"):
            compile_kernel(k, required_reuse={("x", 0): ["Rb"]})

    def test_recheck_reuse_after_group_boundaries(self):
        k = Kernel("groups", (), {v: Reg() for v in "abcdefgh"}, (Block("entry", (
            Inst("x", "FFMA $0,$1,$2,$3", ("g",), ("a", "b", "c")),
            Inst("mid", "IADD $0,PT,$1,$2", ("d",), ("f", "e")),
            Inst("y", "FFMA $0,$1,$2,$3", ("h",), ("a", "b", "d")),
            Inst("ret", "EXIT", effect="branch"),
        )),))
        pins = {v: i for i, v in enumerate(k.regs)}
        s = Session(k, pins=pins, reuse=False)
        reply = apply(s, {"op": "require_reuse", "id": "x", "slots": ["Ra"]})
        self.assertTrue(reply["ok"], reply.get("error"))
        self.assertFalse(s.compiled.machine.instructions[1].controls["yield_val"])
        self.assertEqual(s.compiled.machine.plan_reuse(add=False).required[0].consumer, 2)

    def test_required_reuse_guides_recoloring(self):
        k = Kernel("reuse_colors", (), {v: Reg() for v in "abc"}, (Block("entry", (
            *(Inst(v, "MOV32I $0, 1", (v,)) for v in "abc"),
            *(Inst(str(n), "MOV RZ, $0", uses=(v,)) for n, v in enumerate("acab")),
            Inst("ret", "EXIT", effect="branch"),
        )),))
        s = Session(k, reuse=False)
        mark = {"op": "require_reuse", "id": "0", "slots": ["Rb"]}
        result = apply(s, mark)
        self.assertTrue(result["ok"], result.get("error"))
        bindings = s.compiled.allocation.bindings
        self.assertNotEqual(bindings["a"] % 2, bindings["c"] % 2)
        row = s.dispatch({"op": "check", "ids": ["0"]})["rows"][0]
        self.assertEqual(row["reuse_info"]["Rb"]["consumer"]["id"], "2")
        self.assertEqual(row["reuse"], ["Rb"])

    def test_invalid_reuse_queries(self):
        s = self.s
        for bad in [[], {"x": ["Ra"]}, {("a", False): ["Ra"]}, {("a", 0): None},
                    {(0, 1): ["Ra"]}, {("a", 0): ["Rd"]}]:
            with self.assertRaises(ValueError):
                compile_kernel(s.kernel, required_reuse=bad)
        revision = s.revision
        for part, slots in [(False, ["Ra"]), (-1, ["Rb"]), (0, []), (1, "Ra"),
                            (None, ["Ra"]), ([], ["Ra"]), (0, [{}]), (0, ["Ra", "Rb", "Rz"])]:
            bad = {"op": "require_reuse", "id": "add", "part": part, "slots": slots}
            self.assertEqual(apply(s, bad)["kind"], "invalid_edit")
        self.assertEqual(apply(s, {"op": "release_reuse", "id": "add", "slots": ["Ra"]})["kind"],
                         "invalid_edit")
        self.assertEqual(s.revision, revision)

    def test_tune_previews_reproducible_edits(self):
        s = Session(ffma_kernel(), bank_aware=False, reuse=False)
        before = s.revision
        result = s.dispatch({"op": "tune", "id": "x"})
        self.assertEqual(result["target"]["id"], "x")
        self.assertEqual(before, s.revision)
        best = result["candidates"][0]
        self.assertTrue(best["ok"], best)
        self.assertLess(best["delta"]["banks"]["hot_conflicts"], 0)
        self.assertTrue(any(c["edits"][0]["op"] == "pin" for c in result["candidates"]))
        self.assertTrue(any(c["edits"][0]["op"] == "require_reuse" for c in result["candidates"]))
        self.assertEqual(apply(s, *best["edits"])["revision"], best["revision"])
        self.assertTrue(s.dispatch({"op": "inspect"})["options"]["bank_aware"])

    def test_schedule_mode_is_part_of_the_baseline(self):
        k = Kernel("chain", (), {v: Reg() for v in "abx"}, (Block("entry", (
            Inst("pair", "IADD $0,PT,$1,$2; IMAD $0,$0,7,$2", ("x",), ("a", "b"),
                 effect="inline", early=True),
            Inst("exit", "EXIT", effect="branch"),
        )),))
        default, tuned = Session(k), Session(k, schedule_mode="tuned")
        self.assertNotEqual(default.revision, tuned.revision)
        self.assertEqual(tuned.dispatch({"op": "inspect"})["schedule_mode"], "tuned")
        result = tuned.dispatch({"op": "check"})
        self.assertTrue(result["verified"])
        self.assertEqual(result["rows"][1]["distance"], 5)
        self.assertIn("iadd-to-imad-ra", result["rows"][1]["limits"][0]["rule"])
        self.assertFalse(apply(tuned, {"op": "options", "schedule_mode": "default"})["ok"])
        self.assertEqual(tuned.dispatch(default.dispatch({"op": "patch"})["patch"])["kind"],
                         "stale_revision")

    def test_rewrite_and_restore_selected_form(self):
        s = self.s
        self.assertTrue(apply(s, {"op": "select", "id": "add", "choice": 1})["ok"])
        saved = s.revision
        body = "MOV32I $t0,0xffffffff; IADD3 $0,$1,$2,$t0; IADD $0,PT,$0,1"
        rewrite = {"op": "rewrite", "id": "add", "temps": 1, "sass": body}
        result = apply(s, rewrite, {"op": "pin", "reg": "add.tmp0", "base": 10})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["proofs"]["add"]["terms"], [
            {"factors": ["a"], "coefficient": 1}, {"factors": ["b"], "coefficient": 1}])
        self.assertEqual(s.compiled.ids.count("add"), 3)
        self.assertIn("MOV32I R10, 0xffffffff", s.compiled.sass)
        self.assertIsNone(s.dispatch({"op": "inspect"})["instructions"][2]["choice"])
        self.assertFalse(apply(s, {"op": "restore", "id": "add"})["ok"])
        self.assertTrue(apply(s, {"op": "unpin", "reg": "add.tmp0"},
                              {"op": "restore", "id": "add"})["ok"])
        self.assertEqual(s.revision, saved)
        self.assertIn("IADD3 ", s.compiled.sass)

    def test_proof_failure_and_witness(self):
        s, rev = self.s, self.s.revision
        rejected = apply(s, {"op": "insert", "before": "add", "id": "pad", "sass": "NOP"},
                         {"op": "rewrite", "id": "add", "sass": "IMAD $0,$1,$1,$2"})
        self.assertEqual(rejected["kind"], "equivalence")
        c = rejected["counterexample"]
        a, b = c["inputs"]["a"], c["inputs"]["b"]
        self.assertEqual(c["expected"], (a + b) & 0xffffffff)
        self.assertEqual(c["actual"], (a * a + b) & 0xffffffff)
        self.assertNotEqual(c["expected"], c["actual"])
        self.assertEqual(s.revision, rev)
        # 2**31 * x * (x-1) is zero for every 32-bit x, but its formal
        # coefficients do not vanish. No witness is not a proof.
        inconclusive = apply(s, {"op": "rewrite", "id": "add", "temps": 2,
                              "sass": "MOV32I $t0,0x80000000; IMAD $t1,$1,$1,RZ; "
                                      "IADD $t1,PT,$t1,-$1; IMAD $t0,$t0,$t1,RZ; "
                                      "IADD3 $0,$1,$2,$t0"})
        self.assertEqual(inconclusive["kind"], "equivalence")
        self.assertIsNone(inconclusive["counterexample"])
        self.assertEqual(s.revision, rev)

    def test_private_insert_anchor_and_replay(self):
        s = self.s
        insert = {"op": "insert", "before": "add", "id": "probe", "uses": ["a", "b"],
                  "temps": 1, "sass": "IADD $t0, PT, $0, $1; NOP;"}
        result = apply(s, insert)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(s.compiled.ids[2:5], ("probe", "probe", "add"))
        self.assertEqual(s.dispatch({"op": "inspect"})["order_locks"], ["add", "probe"])
        self.assertFalse(apply(s, {"op": "move", "id": "out", "before": "add"})["ok"])
        self.assertTrue(apply(s, {"op": "order"})["ok"])
        self.assertEqual(s.compiled.ids[2:5], ("probe", "probe", "add"))
        restored = Session(add_kernel())
        self.assertEqual(restored.dispatch(s.dispatch({"op": "patch"})["patch"])["revision"], s.revision)
        self.assertTrue(apply(s, {"op": "restore", "id": "probe"})["ok"])
        self.assertNotIn("probe.tmp0", s.kernel.regs)
        self.assertNotIn("probe", s.compiled.ids)

    def test_reject_hidden_effects_and_undefined_sources(self):
        s, rev = self.s, self.s.revision
        for body in ["MOV $1,$0", "STG.E [$0],$0", "EXIT", "S2R $0,SR_CLOCKLO",
                     "NOP;[7:7:{}:1:0]", "IADD $0,P0,$1,$2", "@P0 IADD $0,PT,$1,$2",
                     "MOV $0,R1", "MOV $0,$t0", "MOV $0,$0", "NOP", "NOP; " * 17,
                     "IMAD.HI $0,$1,1,$2", "MOV32I $0,0x100000000", "IADD $0,PT,$1,$2; #label(x)"]:
            with self.subTest(body=body):
                err = apply(s, {"op": "rewrite", "id": "add", "sass": body})
                self.assertEqual(err["kind"], "sequence", err)
                self.assertEqual(s.revision, rev)
        for edit in [{"op": "rewrite", "id": "st", "sass": "NOP"},
                     {"op": "insert", "id": "bad", "before": "add", "uses": ["ptr"], "sass": "NOP"},
                     {"op": "insert", "id": "out", "before": "add", "sass": "NOP"},
                     {"op": "insert", "id": "bad", "before": "add", "uses": ["a"], "sass": "MOV $0,RZ"}]:
            self.assertFalse(apply(s, edit)["ok"], edit)
        self.assertEqual(s.revision, rev)

    def test_scratch_cannot_alias_an_input(self):
        s = self.s
        failed = apply(s, {"op": "rewrite", "id": "add", "temps": 1,
                           "sass": "MOV $t0,$1; IADD $0,PT,$t0,$2"},
                       {"op": "pin", "reg": "b", "base": 3},
                       {"op": "pin", "reg": "add.tmp0", "base": 3})
        self.assertEqual(failed["kind"], "live_conflict")
        self.assertNotIn("add.tmp0", s.kernel.regs)

    def test_full_word_immediates(self):
        k = Kernel("inc", (), {"a": Reg(), "b": Reg(), "c": Reg()}, (Block("entry", (
            Inst("minus", "IADD $0,PT,$1,0xffffffff", ("b",), ("a",)),
            Inst("mul", "IMAD $0,$1,$2,0x80000000", ("c",), ("a", "b")),
            Inst("exit", "EXIT", effect="branch"),
        )),))
        s = Session(k)
        result = apply(s, {"op": "rewrite", "id": "minus", "sass": "IADD3 $0,$1,-0x1,RZ"},
                       {"op": "rewrite", "id": "mul", "sass": "IMAD $0,$2,$1,-2147483648"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIn("0xffffffff", s.compiled.sass)
        self.assertIn("0x80000000", s.compiled.sass)

    def test_locks_keep_an_issue_site(self):
        k = Kernel("copy", (), {"a": Reg(), "b": Reg()}, (Block("entry", (
            Inst("a", "MOV32I $0, 1", ("a",), remat=True),
            Inst("move", "MOV $0,$1", ("b",), ("a",), copy=True),
            Inst("exit", "EXIT", effect="branch"),
        )),))
        s = Session(k)
        self.assertNotIn("move", s.compiled.ids)
        rev = s.revision
        self.assertTrue(apply(s, {"op": "lock", "id": "move"})["ok"])
        self.assertIn("move", s.compiled.ids)
        self.assertTrue(apply(s, {"op": "unlock", "id": "move"})["ok"])
        self.assertEqual(s.revision, rev)

    def test_pressure_rematerialization_and_spill_diffs(self):
        k = add_kernel()
        b, = k.blocks
        k = replace(k, blocks=(replace(b, instructions=tuple(
            replace(i, remat=True) if i.id == "out" else i for i in b.instructions)),))
        s = Session(k, max_regs=3)
        move = {"op": "move", "id": "out", "before": "a"}
        result = s.dispatch({"op": "preview", "candidates": [
            [move], [move, {"op": "options", "rematerialize": True}],
            [move, {"op": "options", "spill": True}]]})
        rejected, remat, spill = result["candidates"]
        self.assertEqual(rejected["kind"], "pressure")
        self.assertEqual(remat["summary"]["allocation"]["rematerialized"], ["ptr"])
        self.assertEqual(spill["summary"]["allocation"]["spills"], {"ptr": -8})
        self.assertTrue(any(c["after"] and c["after"]["origin"] == "reload ptr"
                            for c in spill["changes"]["rows"]))
        self.assertTrue(apply(s, *remat["edits"])["ok"])
        self.assertEqual(apply(s, {"op": "lock", "id": "out"})["kind"], "pressure")

    def test_incomplete_candidate_scenario_stays_unranked(self):
        s = Session(add_kernel(), max_regs=3)
        q = {"op": "preview", "objective": "cycles", "scenario": "known",
             "scenarios": {"known": {"LDC": 12, "LDC.rd_sb": 3, "STG.rd_sb": 3, "STG": 10}},
             "candidates": [[{"op": "move", "id": "out", "before": "a"},
                             {"op": "options", "spill": True}], []]}
        result = s.dispatch(q)
        self.assertEqual(result["candidate_cycles"], [result["baseline_cycles"], None])
        spilled = result["candidates"][-1]
        self.assertTrue(spilled["ok"], spilled.get("error"))
        self.assertIsNone(spilled["delta"]["paths"][0]["scenarios"]["known"])
        self.assertIn("LDL.wr_sb", spilled["summary"]["paths"][0]["scenarios"]["known"]["missing"])
        self.assertGreater(spilled["delta"]["allocation"]["frame_size"], 0)

    def test_invalid_requests(self):
        s, rev = self.s, self.s.revision
        for command in [None, [], {}, {"op": "check", "unknown": False}, {"op": "bogus"},
                        {"op": "apply", "edits": []}, {"op": "preview", "candidates": {}},
                        {"op": "fill", "before": "bad"}, {"op": "fill", "before": "a", "limit": -1}]:
            self.assertFalse(s.dispatch(command)["ok"], command)
        for edit in [{"op": "move", "id": "a", "after": "s", "before": "t"},
                     {"op": "move", "id": "a", "before": "a"},
                     {"op": "pin", "reg": "b", "base": False},
                     {"op": "select", "id": "add", "choice": -1},
                     {"op": "select", "id": "bad", "choice": 0},
                     {"op": "lock", "id": "a", "before": "b"},
                     {"op": "options", "reuse": "false"}, {"op": "rewrite"}]:
            self.assertFalse(apply(s, edit)["ok"], edit)
        self.assertEqual(s.revision, rev)


if __name__ == "__main__":
    unittest.main()
