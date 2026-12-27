"""Search for smaller exactly equivalent scalar regions and replay the edits."""
from dataclasses import replace
import json
import os
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_validation import ValidationError, find_semu
from sassllvm.model import Block, Inst, Kernel, Reg
from test_editor_regions import SOURCE, apply, arithmetic, vector


def program(*instructions):
    regs = {v: Reg() for i in instructions for v in i.defs + i.uses}
    body = (*instructions, Inst("exit", "EXIT", effect="branch"))
    return Kernel("fusion", (), regs, (Block("entry", body),))


def op(name, text, operands=""):
    return Inst(name, text, (name,), tuple(operands))


QUERY = {"op": "fuse", "id": "add"}


class Fusion(unittest.TestCase):
    def test_commutations_paging_cache_and_replay(self):
        s = Session(arithmetic())
        rev = s.revision
        first = s.dispatch(dict(QUERY, limit=1, compact=True, ids=[]))
        self.assertEqual(first["objective"], "size")
        self.assertEqual(first["available"], 2)
        self.assertEqual(first["next_offset"], 1)
        self.assertEqual(first["search"], dict(examined=1, matched=1, truncated=False, skipped=[]))
        second = s.dispatch(dict(QUERY, limit=1, offset=1))
        self.assertIsNone(second["next_offset"])
        a, = first["candidates"]
        b, = second["candidates"]
        self.assertEqual(a["edits"][0]["sass"], "IMAD $0,$1,$2,$3")
        self.assertEqual(b["edits"][0]["sass"], "IMAD $0,$2,$1,$3")
        self.assertEqual(a["delta"]["emitted_count"], -1)
        self.assertEqual(b["delta"]["emitted_count"], -1)
        self.assertEqual(s.revision, rev)
        with patch("sassllvm.editor.compile_kernel", side_effect=AssertionError("uncached preview")):
            self.assertEqual(apply(s, *a["edits"])["revision"], a["revision"])
        replay = Session(arithmetic())
        self.assertTrue(replay.dispatch(json.loads(json.dumps(s.dispatch({"op": "patch"})["patch"])))["ok"])
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)
        self.assertEqual(apply(s, {"op": "restore", "id": "add"})["revision"], rev)
        for options in ({"depth": 1}, {"depth": 9}, {"depth": 3.0}, {"offset": -1},
                        {"id": "absent"}, {"limit": False}, {"focus": "mul"}):
            self.assertFalse(s.dispatch({**QUERY, **options})["ok"])

    def test_protected_inputs_and_boundaries(self):
        k = arithmetic()
        mul, add, _ = k.instructions
        use = Inst("other", "MOV $0,$1", ("z",), ("x",))
        fence = Inst("wait", "NOP", effect="fence")
        for candidate in (Session(k, pins={"x": 3}), Session(replace(k, aliases=(("x", "named"),))),
                          Session(program(mul, add, use)), Session(program(mul, fence, add))):
            trial = candidate.dispatch(QUERY)
            self.assertTrue(trial["ok"])
            self.assertEqual(trial["available"], 0)
            self.assertTrue(trial["search"]["skipped"][0]["reason"])
        s = Session(program(mul, replace(fence, effect="pure"), add))
        request = s.dispatch(QUERY)["candidates"][0]["edits"]
        self.assertEqual(request[0], {"op": "move", "id": "mul", "before": "add"})
        self.assertTrue(apply(s, {"op": "lock", "id": "wait"})["ok"])
        self.assertEqual(s.dispatch(QUERY)["available"], 0)
        self.assertFalse(apply(s, *request)["ok"])
        self.assertTrue(apply(s, {"op": "unlock", "id": "wait"}, *request)["ok"])

    def test_integer_forms_and_search_depth(self):
        p = program(op("x", "IADD $0,PT,$1,$2", "ab"), op("y", "MOV $0,$1", "x"),
                    op("add", "IADD $0,PT,$1,$2", "yc"))
        s = Session(p)
        for depth in (2, 3):
            response = s.dispatch(dict(QUERY, depth=depth))
            self.assertEqual(response["available"], depth - 1)
            best = response["candidates"][0]
            self.assertEqual(best["delta"]["emitted_count"], 1 - depth)
            if depth == 3:
                self.assertEqual(best["edits"][0]["sass"], "IADD3 $0,$1,$2,$3")
        ranked = s.dispatch(dict(QUERY, objective="banks"))
        self.assertEqual(ranked["objective"], "banks")
        self.assertTrue(all(c["ok"] for c in ranked["candidates"]))

    def test_fixed_alias_across_move(self):
        mul, add, _ = arithmetic().instructions
        k = program(mul, op("d", "MOV32I $0,1"), add)
        self.assertEqual(Session(k).dispatch(QUERY)["available"], 2)
        result = Session(k, pins={"a": 4, "d": 4}).dispatch(QUERY)
        self.assertEqual(result["available"], 0)
        self.assertIn("WAR on R4", result["search"]["skipped"][0]["reason"])

    def test_bit_selection_permutation_and_rotation(self):
        cases = {
            "LOP3.LUT $0,$1,$2,$3,0xbe,!PT": (
                op("x", "LOP3.LUT $0,$1,$2,RZ,0x3c,!PT", "ab"),
                op("z", "LOP3.LUT $0,$1,$2,RZ,0xfc,!PT", "xc")),
            "LOP3.LUT $0,$1,0xaaaaaaaa,$2,0xb8,!PT": (
                op("x", "LOP3.LUT $0,$1,0x55555555,RZ,0xc0,!PT", "a"),
                op("y", "LOP3.LUT $0,$1,0xaaaaaaaa,RZ,0xc0,!PT", "b"),
                op("z", "LOP3.LUT $0,$1,$2,RZ,0xfc,!PT", "xy")),
            "PRMT $0,$1,0x8880,RZ": (
                op("x", "SHF.L.U32 $0,$1,24,RZ", "a"), op("z", "SHF.R.S32.HI $0,RZ,24,$1", "x")),
            "SHF.R.W.U32 $0,$1,1,$1": (
                op("x", "SHF.R.U32.HI $0,RZ,1,$1", "a"), op("y", "SHF.L.U32 $0,$1,31,RZ", "a"),
                op("z", "LOP3.LUT $0,$1,$2,RZ,0xfc,!PT", "xy")),
            "MOV $0,$1": (op("x", "BREV $0,$1", "a"), op("z", "BREV $0,$1", "x")),
        }
        for body, instructions in cases.items():
            with self.subTest(body=body):
                s = Session(program(*instructions))
                result = s.dispatch(dict(QUERY, id="z"))
                self.assertTrue(result["available"])
                self.assertTrue(all(c["ok"] for c in result["candidates"]))
                best = result["candidates"][0]
                self.assertEqual(best["edits"][-1]["sass"], body)
                self.assertEqual(best["delta"]["emitted_count"], 1 - len(instructions))
                self.assertIn("nodes", best["proofs"]["z"])
                self.assertTrue(apply(s, *best["edits"])["ok"])

    def test_bounded_search_through_binary_tree(self):
        body = [op(f"v{i}", "MOV $0,$1", "a") for i in range(8)]
        for index in range(0, 14, 2):
            body.append(op(f"v{len(body)}", "IADD $0,PT,$1,$2", (f"v{index}", f"v{index+1}")))
        s = Session(program(*body))
        result = s.dispatch(dict(QUERY, id="v14", depth=8, limit=2))
        self.assertTrue(result["search"]["truncated"])
        self.assertEqual(result["search"]["examined"], 32)
        self.assertEqual(len(result["candidates"]), 2)
        self.assertTrue(all(c["ok"] for c in result["candidates"]))

    @unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "opt-in search stress")
    def test_all_tables_counts_and_rotate_amounts(self):
        rng = Random(90210)

        def check(*body):
            s = Session(program(*body))
            result = s.dispatch(dict(QUERY, id="z", compact=True, ids=[]))
            self.assertTrue(result["available"], body)
            for trial in result["candidates"]:
                self.assertTrue(trial["ok"], (body, trial.get("error")))

        for table in range(256):
            check(op("x", f"LOP3.LUT $0,$1,$2,RZ,{table},!PT", "ab"),
                  op("z", f"LOP3.LUT $0,$1,$2,RZ,{rng.randrange(256)},!PT", "xc"))
            check(op("x", f"LOP3.LUT $0,$1,{rng.randrange(1 << 32)},RZ,{table},!PT", "a"),
                  op("z", f"LOP3.LUT $0,$1,$2,RZ,{rng.randrange(256)},!PT", "xb"))
        for count in range(64):
            for wrap in ("", ".W"):
                check(op("x", f"SHF.L{wrap}.U32 $0,$1,{count},RZ", "a"),
                      op("z", "IADD $0,PT,$1,$2", "xb"))
        for count in range(1, 32):
            check(op("x", f"SHF.R.U32.HI $0,RZ,{count},$1", "a"),
                  op("y", f"SHF.L.U32 $0,$1,{32-count},RZ", "b"),
                  op("z", "LOP3.LUT $0,$1,$2,RZ,0xfc,!PT", "xy"))


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class LLVM(unittest.TestCase):
    def compare(self, mode, backend):
        selected = select_ir(SOURCE)
        s = Session(selected, order_strategy="default", schedule_mode=mode)
        ids = {i.origin: i.id for i in s.kernel.instructions}
        original = len(s.compiled.ids)
        for target, mnemonic in (("IADD", "IMAD"), ("LOP3", "PRMT")):
            query = s.dispatch(dict(QUERY, id=ids[target]))
            self.assertTrue(query["available"], query.get("search"))
            best = query["candidates"][0]
            self.assertTrue(best["ok"], best.get("error"))
            self.assertTrue(best["edits"][-1]["sass"].startswith(mnemonic))
            self.assertTrue(apply(s, *best["edits"])["ok"])
        self.assertEqual(len(s.compiled.ids), original - 2)
        replay = Session(selected, order_strategy="default", schedule_mode=mode, allow_execution=backend)
        batch = s.dispatch({"op": "patch"})["patch"]
        case = vector(369)
        report = replay.dispatch(dict(batch, op="validate", cases=[case]))
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["candidate_revision"], s.revision)
        self.assertTrue(replay.dispatch(batch)["ok"])
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)

    def test_semu(self):
        try:
            find_semu()
        except ValidationError as error:
            self.skipTest(str(error))
        self.compare("default", "semu")

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_gpu(self):
        for mode in ("default", "tuned"):
            self.compare(mode, "gpu")


if __name__ == "__main__":
    unittest.main()
