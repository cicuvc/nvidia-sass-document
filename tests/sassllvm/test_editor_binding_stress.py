"""Generated LLVM reductions with crossed local bindings under pressure."""
from itertools import product
import os
from pathlib import Path
from random import Random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm import select_ir
from sassllvm.editor import Session
from test_editor_gpu import bind, run
from test_ordering_stress import generate, LANES


def operands(k, seed, budget):
    rng = Random(seed)
    defining = {v: i for i in k.instructions for v in i.defs}
    sel = rng.choice([i for i in k.instructions if i.origin == "SEL"])
    cmp = defining[sel.uses[0]]
    left, right = (defining[v] for v in cmp.uses)
    store, = (i for i in k.instructions if i.effect == "store")
    a, b = rng.sample(range(budget), 2)
    addr, predicate = 2 * rng.randrange(budget // 2), rng.randrange(7)
    # The compare swaps the two load destinations. Both original values
    # remain live for the multiply and shift feeding the select.
    return [
        bind(left, "def", 0, a), bind(right, "def", 0, b),
        bind(left, "use", 0, addr), bind(right, "use", 1, 4),
        bind(cmp, "use", 0, b), bind(cmp, "use", 1, a), bind(cmp, "def", 0, predicate),
        bind(sel, "use", 0, (predicate + 1) % 7),
        bind(sel, "use", 1, b), bind(sel, "use", 2, a), bind(sel, "def", 0, a),
        bind(store, "use", 1, addr), bind(store, "use", 0, (addr + 2) % budget),
        bind(store, "use", 2, 8),
    ]


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == os.environ.get("SASSLLVM_STRESS") == "1",
                     "set SASSLLVM_GPU=1 and SASSLLVM_STRESS=1 for constrained operand tests")
class OperandMatrix(unittest.TestCase):
    def test_locally_bound_reductions(self):
        seen = set()
        for seed in range(8):
            source, data, expected = generate(seed)
            k = select_ir(source)
            for budget, strategy, mode in product((10, 16), ("source", "pressure"), ("default", "tuned")):
                with self.subTest(seed=seed, budget=budget, strategy=strategy, mode=mode):
                    s = Session(k, max_regs=budget, order_strategy=strategy, schedule_mode=mode,
                                spill=True, rematerialize=True)
                    edits = operands(k, seed, budget)
                    original = s.revision
                    query = {"op": "preview", "candidates": [edits], "ids": [], "focus": edits[4]["id"]}
                    trial, = s.dispatch(query)["candidates"]
                    self.assertTrue(trial["ok"], trial.get("error"))
                    self.assertEqual(s.revision, original)
                    result = s.dispatch({"op": "apply", "base": original, "edits": edits,
                                         "ids": [], "focus": query["focus"]})
                    self.assertEqual(result, trial)
                    self.assertEqual(len(result["operand_bindings"]), len(edits))
                    self.assertEqual(set(result["target"]["reads"]),
                                     {f"R{e['base']}" for e in edits[4:6]})
                    alloc = s.compiled.allocation
                    self.assertLessEqual(alloc.usage["R"], budget)
                    for key in ("spills", "predicate_spills", "rematerialized"):
                        if getattr(alloc, key):
                            seen.add(key)
                    self.assertEqual(run(s, expected, LANES, inputs=(data,)), expected)
        self.assertEqual(seen, {"spills", "predicate_spills", "rematerialized"})


if __name__ == "__main__":
    unittest.main()
