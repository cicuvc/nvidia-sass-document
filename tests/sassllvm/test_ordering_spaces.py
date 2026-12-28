"""Cross-space memory ordering, synchronization and guarded tile transposes."""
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
from experiments.sm120_schedule import tiles
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import STRATEGIES, OrderError, memory_space, order, validate_order
from sassllvm.pipeline import compile_kernel


def block(*insts):
    regs = {v: Reg() for inst in insts for v in inst.defs + inst.uses}
    return Kernel("memory", (), regs, (Block("bb", insts),))


G = Inst("g", "LDG.E ...", effect="load", origin="LDG")
S = Inst("s", "LDS ...", effect="load", origin="LDS")
GW = Inst("gw", "STG.E ...", effect="store", origin="STG")
SW = Inst("sw", "STS ...", effect="store", origin="STS")
L = Inst("local", "LDL.S16 $0,[$1+$2]", effect="load", origin="LOCAL_LOAD_SIGNED_REG")
LW = Inst("lw", "STL.128 [$1],$0", effect="store", origin="LOCAL_STORE128_IMM")
C = Inst("lut", "LDC.64 $0,c[0x3][$1]", effect="load", origin="LDC3_64_A32")
SHFL = Inst("exchange", "SHFL.BFLY PT, $0, $1, 1, 31", ("r",), ("a",),
            effect="fence", origin="SHFL")


class SpaceEdges(unittest.TestCase):
    def test_frame_and_table_provenance(self):
        self.assertEqual([memory_space(i) for i in (L, LW, C)], ["local", "local", "constant"])
        for inst in (replace(C, effect="store"), replace(C, text="LDC.64 $0,c[0x0][$1]"),
                     replace(C, origin="LDC3_SIGNED_A64"), replace(L, origin="LOCAL_LOAD_IMM"),
                     replace(LW, origin="LOCAL_STORE128"), replace(LW, effect="fence")):
            self.assertIsNone(memory_space(inst))
        for inst in (L, LW, C):
            for other in (GW, SW):
                validate_order(block(inst, other), block(other, inst))
            for fence in (replace(GW, effect="inline"), replace(SW, effect="fence"), SHFL):
                with self.assertRaises(OrderError):
                    validate_order(block(inst, fence), block(fence, inst))
        validate_order(block(C, LW), block(LW, C))
        with self.assertRaisesRegex(OrderError, "memory"):
            validate_order(block(L, LW), block(LW, L))
        unknown = replace(G, origin="")
        with self.assertRaisesRegex(OrderError, "memory"):
            validate_order(block(unknown, LW), block(LW, unknown))

    def test_known_provenance_and_matching_mnemonic(self):
        for site, suffix, fmt, space in ((S, "", ".U8", "shared"), (SW, "64_A64", ".64", "shared"),
                                         (S, "_SIGNED_A64", ".S8", "shared"), (G, "64", ".64", "global"),
                                         (GW, "128", ".128", "global"), (G, "_SIGNED", ".S16", "global")):
            inst = replace(site, origin=site.origin + suffix + " line 25",
                           text=site.text.replace(" ", fmt + " ", 1))
            self.assertEqual(memory_space(inst), space)
        for i in (replace(G, text="LDG.E.STRONG.GPU ..."), replace(G, text="LDGSTS.E ..."),
                  replace(G, text="LDG.E ...; STS ..."), replace(G, text=S.text),
                  replace(G, origin="LDG128"), replace(G, origin=""),
                  replace(G, effect="store"), replace(G, alternatives=(S.text,))):
            self.assertIsNone(memory_space(i))
            with self.assertRaisesRegex(OrderError, "memory"):
                validate_order(block(i, SW), block(SW, i))

    def test_complete_permutations(self):
        # Compare the sparse graph used by the scheduler to pairwise
        # memory consistency. Unknown provenance and collectives touch
        # every space, including constants that have no ordinary store.
        cases = (
            ((G, SW), (GW, S, replace(GW, id="gw2"))),
            ((C, LW), (GW, S, L)),
            ((SW, G, C), (LW, L)),
        )
        domains = {"g": 1, "gw": 1, "gw2": 1, "s": 2, "sw": 2, "local": 4, "lw": 4, "lut": 8}
        for pivot in (replace(G, id="read", origin=""), replace(SW, id="write", origin=""), SHFL):
            spaces = domains | {pivot.id: 15}
            for prefix, suffix in cases:
                ops = (*prefix, pivot, *suffix)
                required = [(a.id, b.id) for n, a in enumerate(ops) for b in ops[n + 1:]
                            if spaces[a.id] & spaces[b.id] and not a.effect == b.effect == "load"]
                k = block(*ops)
                for trial in permutations(ops):
                    pos = {i.id: n for n, i in enumerate(trial)}
                    try:
                        validate_order(k, block(*trial))
                    except OrderError:
                        valid = False
                    else:
                        valid = True
                    self.assertEqual(valid, all(pos[a] < pos[b] for a, b in required), pos)

    def test_fences_locks_and_value_dependencies(self):
        validate_order(block(G, SW), block(SW, G))
        validate_order(block(GW, S), block(S, GW))
        with self.assertRaisesRegex(OrderError, "locked"):
            validate_order(block(G, SW), block(SW, G), locked={"g"})
        load, store = replace(G, defs=("data",)), replace(SW, uses=("data",))
        with self.assertRaisesRegex(OrderError, "RAW"):
            validate_order(block(load, store), block(store, load))
        for inst in (replace(G, effect="fence"), replace(G, effect="inline"),
                     Inst("atom", "ATOMG.E.ADD ...", effect="fence"),
                     Inst("sync", "BAR.SYNC 0", effect="fence")):
            self.assertIsNone(memory_space(inst))
            for peer in (SW, GW, Inst("alu", "MOV ...")):
                with self.assertRaises(OrderError):
                    validate_order(block(inst, peer), block(peer, inst))


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class Transpose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.k = select_ir(tiles.source("transpose32"))

    def test_llvm_local_and_constant_spaces(self):
        for name, space, prefix in (("private", "local", "LOCAL_"), ("table", "constant", "LDC3_")):
            kernel = select_ir((ROOT / f"llvm-sass/examples/{name}.ll").read_bytes())
            report = Session(kernel).dispatch({"op": "inspect", "compact": True})
            selected = [i for i in report["instructions"] if i["origin"].startswith(prefix)]
            self.assertGreaterEqual(len(selected), 2)
            self.assertEqual({i["memory_space"] for i in selected}, {space})

    def test_batch_loads_without_crossing_cta_barrier(self):
        k = self.k
        for strategy in STRATEGIES:
            validate_order(k, order(k, strategy=strategy))
        session = Session(k)
        info = session.dispatch({"op": "inspect", "compact": True})
        spaces = [i["memory_space"] for i in info["instructions"] if "memory_space" in i]
        self.assertEqual(spaces, ["global", "shared"] * 8 + ["shared", "global"] * 8)
        result = session.dispatch({"op": "apply", "base": session.revision, "edits": [{"op": "order"}]})
        self.assertTrue(result["ok"], result.get("error"))
        ops = [i.origin for i in session.kernel.instructions if i.effect in ("load", "store", "fence")]
        self.assertEqual(ops, ["LDG"] * 8 + ["STS"] * 8 + ["BAR_SYNC"] + ["LDS"] * 8 + ["STG"] * 8)
        self.assertLess(result["delta"]["static_stall_sum"], 0)
        tight = Session(k, order_strategy="default", pressure_retry=True, max_regs=10)
        self.assertLessEqual(tight.compiled.allocation.usage["R"], 10)
        self.assertEqual(tight.compiled.allocation.frame_size, 0)
        self.assertEqual(tight.compiled.ordering["selected"], "pressure")

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_checked_shapes(self):
        rng = Random(426)
        for mode in ("default", "tuned"):
            for name in ("transpose32", "transpose16"):
                k = select_ir(tiles.source(name))
                # Removing provenance recovers the single-domain dependence graph.
                old = replace(k, blocks=tuple(replace(b, instructions=tuple(
                    replace(i, origin="") if memory_space(i) else i for i in b.instructions
                )) for b in k.blocks))
                modules = {key: CudaModule(compile_kernel(order(target), schedule_mode=mode).cubin)
                           for key, target in (("native", old), ("separate", k))}
                tight = Session(k, order_strategy="default", pressure_retry=True,
                                max_regs=10, schedule_mode=mode)
                checked = {**modules, "tight": CudaModule(tight.compiled.cubin)}
                for grid in (1, 3, 32):
                    tiles.run_shape(checked, name, grid, grid * 128, rng)
                if os.environ.get("SASSLLVM_TIMING") == "1":
                    for rep in range(3):
                        for grid in tiles.GRIDS[name]:
                            data = tiles.run_shape(modules, name, grid, grid * 128, rng,
                                                   timing=dict(pairs=13, batch=32, seed=1321 + rep))
                            print(json.dumps(dict(name=name, mode=mode, grid=grid, trial=rep, timing=data)))


if __name__ == "__main__":
    unittest.main()
