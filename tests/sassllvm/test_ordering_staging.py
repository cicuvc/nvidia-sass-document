"""Opt-in ALU placement inside async copy and tensor instruction chains."""
from dataclasses import replace
from itertools import permutations
import os
from pathlib import Path
from random import Random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.allocation import RegisterPressureError
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import OrderError, order, validate_order
from sassllvm.ordering_staging import staging_group
from test_editor_gpu import run


def block(*insts):
    return Kernel("staging", (), {"a": Reg(), "b": Reg()}, (Block("entry", insts),))


COMMIT = Inst("commit", "LDGDEPBAR", effect="fence", origin="CP_COMMIT")
WAIT = Inst("wait", "DEPBAR.LE SB0, 0x0", effect="fence", origin="CP_WAIT")
MMA = Inst("mma", "HMMA.16816.F32.BF16 $0, $1, $2, RZ", effect="fence", origin="MMA_ZERO")
COPY = Inst("copy", "LDGSTS.E.128 [$0], desc[$2][$1]", effect="fence", origin="CP_ASYNC")
MATRIX = Inst("load", "LDSM.16.MT88.4 $0, [$1+0x400]", effect="fence", origin="MATRIX_LOAD4")
A = Inst("a", "MOV32I $0, 3", ("a",))
B = Inst("b", "MOV32I $0, 7", ("b",))


def apply(s, *edits):
    return s.dispatch({"op": "apply", "base": s.revision, "edits": list(edits)})


class Edges(unittest.TestCase):
    def test_interleave_only_recognized_single_sites(self):
        for inst, policy in ((MMA, "matrix"), (MATRIX, "matrix"), (COPY, "async"),
                             (COMMIT, "async"), (WAIT, "async"),
                             (replace(COPY, origin="CP_ASYNC_Z", text="LDGSTS.E.128.ZFILL ..."), "async"),
                             (replace(MATRIX, origin="MATRIX_STORE2", text="STSM.16.M88.2 ..."), "matrix")):
            self.assertEqual(staging_group(inst), policy)
            old, new = block(inst, A), block(A, inst)
            for allowed in (policy, "all"):
                validate_order(old, new, interleave=allowed)
            for disabled in {"none", "matrix", "async"} - {policy}:
                with self.assertRaises(OrderError):
                    validate_order(old, new, interleave=disabled)
            with self.assertRaises(OrderError):
                validate_order(old, new, interleave=policy, locked={inst.id})
        for inst in (replace(COPY, text="@!PT LDS RZ, [RZ]; " * 3 + COPY.text),
                     replace(COPY, effect="inline"), replace(MMA, text="WARPSYNC.ALL; " + MMA.text),
                     replace(WAIT, text="DEPBAR.LE SB0, UR4"), replace(COMMIT, origin="OTHER"),
                     replace(WAIT, text="WARPSYNC.ALL", origin="WARPSYNC"),
                     replace(COPY, text="ATOMG.E ...", origin="ATOMG")):
            self.assertIsNone(staging_group(inst))
            with self.assertRaises(OrderError):
                validate_order(block(inst, A), block(A, inst), interleave="all")

    def test_only_independent_arithmetic_can_cross(self):
        write = Inst("store", "", effect="store")
        for chain in ((COPY, COMMIT, WAIT, MATRIX, MMA), (MATRIX, MMA, write, COPY, COMMIT)):
            k = block(*chain, A)
            for trial in permutations(k.instructions):
                if tuple(i for i in trial if i is not A) == chain:
                    validate_order(k, block(*trial), interleave="all")
                else:
                    with self.assertRaises(OrderError):
                        validate_order(k, block(*trial), interleave="all")
        user = replace(COPY, uses=("a",))
        with self.assertRaisesRegex(OrderError, "RAW"):
            validate_order(block(A, user), block(user, A), interleave="all")

    def test_per_move_authorization_and_patch(self):
        k = block(COMMIT, WAIT, A, B, Inst("end", "EXIT", effect="branch"))
        s = Session(k)
        old = s.revision
        move = {"op": "move", "id": "a", "before": "wait", "interleave": "async"}
        other = {"op": "move", "id": "b", "before": "wait"}
        self.assertEqual(apply(s, move, other)["kind"], "order")
        self.assertEqual(apply(s, dict(move, interleave="matrix"))["kind"], "order")
        self.assertEqual(apply(s, dict(move, interleave=True))["kind"], "invalid_edit")
        self.assertEqual(s.revision, old)
        inspect = s.dispatch({"op": "inspect"})
        self.assertEqual(inspect["instructions"][1]["interleave_group"], "async")
        relaxed = s.dispatch({"op": "inspect", "interleave": "async"})
        self.assertNotEqual(inspect["blocks"], relaxed["blocks"])
        query = {"op": "fill", "before": "wait"}
        self.assertEqual(s.dispatch(query)["available"], 0)
        fill = s.dispatch(dict(query, interleave="async"))
        self.assertIn([move], [trial["edits"] for trial in fill["candidates"]])
        hoist = s.dispatch({"op": "hoist", "id": "a", "interleave": "async"})
        self.assertIn([move], [trial["edits"] for trial in hoist["candidates"]])
        self.assertTrue(apply(s, move)["ok"])
        self.assertEqual(apply(s, other)["kind"], "order")
        self.assertTrue(apply(s, {"op": "lock", "id": "a"})["ok"])
        self.assertEqual(s.dispatch({"op": "inspect"})["interleave"], "none")
        replay = Session(k)
        self.assertEqual(replay.dispatch(s.dispatch({"op": "patch"})["patch"])["revision"], s.revision)
        self.assertEqual(s.compiled.cubin, replay.compiled.cubin)


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class Staging(unittest.TestCase):
    def test_pressure_retry_uses_matrix_only_after_regular_exhaustion(self):
        k = select_ir((ROOT / "llvm-sass/examples/mma.ll").read_bytes())
        with self.assertRaises(RegisterPressureError):
            Session(k, max_regs=11, order_strategy="default")
        s = Session(k, max_regs=11, order_strategy="default", pressure_retry=True, spill=True)
        attempts = s.compiled.ordering["attempts"]
        self.assertNotIn("interleave", attempts[0])
        self.assertEqual(attempts[-1]["interleave"], "matrix")
        self.assertEqual(s.compiled.allocation.frame_size, 0)
        self.assertLessEqual(s.compiled.allocation.usage["R"], 11)
        normal = Session(k, order_strategy="default", pressure_retry=True)
        self.assertEqual(len(normal.compiled.ordering["attempts"]), 1)
        self.assertEqual(normal.compiled.cubin, Session(order(k)).compiled.cubin)

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_live_matrix_formats_and_retry(self):
        from test_tensor import native, tile
        for fmt in ("bf16", "f16", "s8", "u8", "u8.s8", "s8.u8", "e4m3", "e5m2",
                    "e4m3.e5m2", "e5m2.e4m3"):
            k = select_ir(native(fmt))
            a, b, c, expected = tile(fmt, 57)
            for mode in ("default", "tuned"):
                s = Session(k, order_strategy="default", schedule_mode=mode, max_regs=11, pressure_retry=True)
                self.assertEqual(s.compiled.ordering["attempts"][-1]["interleave"], "matrix")
                self.assertEqual(run(s, expected, 32, inputs=(a, b, c)), expected)

    def test_repeated_accumulators_and_async_copy_order(self):
        from experiments.sm120_schedule.staged import run_shape, source
        from assembler import CudaModule
        name = "staged_mma8"
        k = select_ir(source(name))
        for mode in ("default", "tuned"):
            opts = dict(order_strategy="default", schedule_mode=mode)
            s = Session(k, **opts)
            images = {"native": s.compiled.cubin}
            for group in ("matrix", "async", "all"):
                orders = s.dispatch({"op": "orders", "interleave": group, "compact": True, "ids": []})
                self.assertTrue(orders["ok"], orders.get("error"))
                trial, = [c for c in orders["candidates"] if c["edits"][0]["strategy"] == "default"]
                self.assertTrue(trial["ok"], trial.get("error"))
                replay = Session(k, **opts)
                self.assertEqual(apply(replay, *trial["edits"])["revision"], trial["revision"])
                validate_order(k, replay.kernel, interleave=group)
                self.assertEqual([i.id for i in k.instructions if i.effect != "pure"],
                                 [i.id for i in replay.kernel.instructions if i.effect != "pure"])
                if group == "matrix":
                    self.assertLess(replay.compiled.allocation.usage["R"], s.compiled.allocation.usage["R"])
                images[group] = replay.compiled.cubin
            if os.environ.get("SASSLLVM_GPU") == "1":
                modules = {key: CudaModule(cubin) for key, cubin in images.items()}
                run_shape(modules, name, 7, 7*32, Random(120))


if __name__ == "__main__":
    unittest.main()
