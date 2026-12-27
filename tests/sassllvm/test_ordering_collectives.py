"""Converged pure exchanges leave room for independent arithmetic."""
from dataclasses import replace
from itertools import permutations
import json
import os
from pathlib import Path
from random import Random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule
from experiments.sm120_schedule import flow
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import STRATEGIES, OrderError, dependencies, order, validate_order
from sassllvm.pipeline import compile_kernel
from sassllvm.warp import data_collective


def block(*insts):
    regs = {v: Reg() for inst in insts for v in inst.defs + inst.uses}
    return Kernel("data", (), regs, (Block("bb", insts),))


SHUFFLE = Inst("exchange", "SHFL.BFLY PT, $0, $1, 1, 31", ("r",), ("a",),
               effect="fence", origin="SHFL")
ARITH = Inst("arith", "IADD $0, PT, $1, 1", ("q",), ("x",))


class CollectiveEdges(unittest.TestCase):
    def test_memory_and_collective_chain(self):
        a = Inst("first", "", effect="load")
        b = Inst("second", "", effect="load")
        c = Inst("store", "", effect="store")
        second = replace(SHUFFLE, id="another", defs=("s",))
        k = block(a, b, SHUFFLE, c, second, ARITH)
        for trial in permutations(k.instructions):
            ids = [i.id for i in trial if i != ARITH]
            legal = set(ids[:2]) == {"first", "second"} and ids[2:] == ["exchange", "store", "another"]
            try:
                validate_order(k, block(*trial))
            except OrderError:
                self.assertFalse(legal, trial)
            else:
                self.assertTrue(legal, trial)
        with self.assertRaisesRegex(OrderError, "collective"):
            validate_order(block(SHUFFLE, second), block(second, SHUFFLE))
        consumer = replace(ARITH, uses=("r",))
        with self.assertRaisesRegex(OrderError, "RAW"):
            validate_order(block(SHUFFLE, consumer), block(consumer, SHUFFLE))
        with self.assertRaisesRegex(OrderError, "locked"):
            validate_order(block(SHUFFLE, ARITH), block(ARITH, SHUFFLE), locked={"exchange"})

    def test_only_single_data_collective_sites(self):
        for origin, mnemonic in (("SHFL line 21", "SHFL.DOWN"), ("SHFL_P", "SHFL.IDX"),
                                 ("REDUX", "REDUX.SUM"), ("VOTE", "VOTE.ANY"),
                                 ("BALLOT", "VOTE.ANY"), ("MATCH_ANY", "MATCH.ANY"),
                                 ("MATCH_ALL64", "MATCH.ALL.U64")):
            inst = replace(SHUFFLE, origin=origin, text=f"{mnemonic} ...")
            self.assertTrue(data_collective(inst), origin)
            validate_order(block(inst, ARITH), block(ARITH, inst))
        for inst in (replace(SHUFFLE, origin="ACTIVE_MASK", text="VOTE.ANY $0, PT, PT"),
                     replace(SHUFFLE, origin="WARPSYNC", text="WARPSYNC.ALL"),
                     replace(SHUFFLE, text="WARPSYNC.ALL; " + SHUFFLE.text),
                     replace(SHUFFLE, text=SHUFFLE.text + "; WARPSYNC.ALL"),
                     replace(SHUFFLE, effect="inline"), replace(SHUFFLE, origin="unknown"),
                     replace(SHUFFLE, text="ATOMG.E ...")):
            self.assertFalse(data_collective(inst))
            with self.assertRaises(OrderError):
                validate_order(block(inst, ARITH), block(ARITH, inst))


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class WarpLoop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.k = select_ir(flow.source("warp_loop"))

    def test_loop_predicate_hoisted_around_exchanges(self):
        k = self.k
        loop = k.blocks[1]
        exchanges = [i.id for i in loop.instructions if data_collective(i)]
        self.assertEqual(len(exchanges), 5)
        self.assertTrue(any(e.kind == "collective" for e in dependencies(loop)))
        for strategy in STRATEGIES:
            scheduled = order(k, strategy=strategy)
            validate_order(k, scheduled)
            self.assertEqual([i.id for i in scheduled.instructions if data_collective(i)], exchanges)
        scheduled = order(k)
        ids = [i.id for i in scheduled.blocks[1].instructions]
        compare = next(i.id for i in loop.instructions if i.origin == "ISETP")
        self.assertLess(ids.index(compare), ids.index(exchanges[-1]))
        s = Session(k, schedule_mode="tuned")
        info = s.dispatch({"op": "inspect"})
        self.assertEqual([r["id"] for r in info["instructions"] if r.get("data_collective")], exchanges)
        edits = [{"op": "order", "block": loop.id}]
        result = s.dispatch({"op": "apply", "base": s.revision, "edits": edits})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(s.kernel.blocks[1], scheduled.blocks[1])
        self.assertLess(result["delta"]["static_stall_sum"], 0)

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_zero_single_and_repeated_backedges(self):
        rng = Random(5001)
        for mode in ("default", "tuned"):
            variants = {"native" if key == "source" else key:
                        CudaModule(compile_kernel(order(self.k, strategy=key), schedule_mode=mode).cubin)
                        for key in STRATEGIES}
            for grid, rounds in flow.checks("warp_loop"):
                with self.subTest(mode=mode, grid=grid, rounds=rounds):
                    flow.run_shape(variants, "warp_loop", grid, rounds, rng)

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1" and os.environ.get("SASSLLVM_TIMING") == "1",
                         "opt-in sm_120 timing")
    def test_compare_full_fence_and_collective(self):
        # Clearing provenance forces exactly the earlier all-fence behavior,
        # including the ordinary list-scheduler priorities. Text is unchanged.
        old = replace(self.k, blocks=tuple(replace(b, instructions=tuple(
            replace(i, origin="") if data_collective(i) else i for i in b.instructions
        )) for b in self.k.blocks))
        rng = Random(7189)
        for mode in ("tuned", "default"):
            modules = {key: CudaModule(compile_kernel(order(k), schedule_mode=mode).cubin)
                       for key, k in (("native", old), ("collective", self.k))}
            for grid, rounds in flow.checks("warp_loop"):
                flow.run_shape(modules, "warp_loop", grid, rounds, rng)
            for rep in range(3):
                for grid, rounds in flow.SHAPES["warp_loop"]:
                    data = flow.run_shape(modules, "warp_loop", grid, rounds, rng,
                                          timing=dict(pairs=13, batch=32, seed=5071 + rep))
                    print(json.dumps(dict(mode=mode, grid=grid, rounds=rounds, trial=rep, timing=data)))


if __name__ == "__main__":
    unittest.main()
