"""Differential sm_120 checks on generated reductions under pressure."""
from itertools import product
import os
from pathlib import Path
from random import Random
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.ordering import STRATEGIES
from test_editor_gpu import run


LANES = 96
MASK = (1 << 32) - 1


def _pack(words):
    return struct.pack(f"<{len(words)}I", *words)


def generate(seed):
    """Generate LLVM SSA and reference words together, without a GPU oracle."""
    rng = Random(seed)
    n = 4 + 2 * (seed % 4)
    lines = [
        "declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()",
        "define void @tree(ptr %out, ptr %src) {",
        "%t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()",
        "%i = zext i32 %t to i64",
        "%base = getelementptr i32, ptr %src, i64 %i",
    ]
    words, inputs = {}, []
    for j in range(2 * n):
        row = [rng.getrandbits(32) for _ in range(LANES)]
        row[:4] = rng.sample([0, 1, 0x7fffffff, 0x80000000, 0xffffffff], 4)
        inputs.extend(row)
        words[f"%v{j}"] = row
        lines += [f"%ptr{j} = getelementptr i32, ptr %base, i64 {j * LANES}",
                  f"%v{j} = load i32, ptr %ptr{j}, align 4"]
    names = list(words)
    rng.shuffle(names)
    pairs = list(zip(names[:n], names[n:], strict=True))
    guards = []
    for j, (x, y) in enumerate(pairs):
        signed = rng.choice((True, False))
        sign = 1 << 31 if signed else 0
        lines.append(f"%p{j} = icmp {'slt' if signed else 'ult'} i32 {x}, {y}")
        guards.append([(a ^ sign) < (b ^ sign) for a, b in zip(words[x], words[y], strict=True)])
    pending = []
    for j, (x, y) in enumerate(pairs):
        multiplier = rng.randrange(1, 1 << 31, 2)
        shift = rng.randint(1, 31)
        target = f"%term{j}"
        lines += [f"%m{j} = mul i32 {x}, {multiplier}",
                  f"%shift{j} = lshr i32 {y}, {shift}",
                  f"{target} = select i1 %p{j}, i32 %m{j}, i32 %shift{j}"]
        words[target] = [(a * multiplier) & MASK if pick else b >> shift
                         for a, b, pick in zip(words[x], words[y], guards[j], strict=True)]
        pending.append(target)

    ops = {"add": int.__add__, "sub": int.__sub__, "mul": int.__mul__,
           "or": int.__or__, "xor": int.__xor__}
    while len(pending) > 1:
        x = pending.pop(rng.randrange(len(pending)))
        y = pending.pop(rng.randrange(len(pending)))
        op = rng.choice(list(ops))
        dst = f"%mix{len(pending)}"
        lines.append(f"{dst} = {op} i32 {x}, {y}")
        words[dst] = [ops[op](a, b) & MASK for a, b in zip(words[x], words[y], strict=True)]
        pending.append(dst)
    result, = pending
    lines += ["%dst = getelementptr i32, ptr %out, i64 %i",
              f"store i32 {result}, ptr %dst, align 4", "ret void", "}"]
    return "\n".join(lines), _pack(inputs), _pack(words[result])


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == os.environ.get("SASSLLVM_STRESS") == "1",
                     "set SASSLLVM_GPU=1 and SASSLLVM_STRESS=1 to run generated reductions")
class OrderingStress(unittest.TestCase):
    def test_trees(self):
        for seed in range(8):
            source, data, expected = generate(seed)
            k = select_ir(source)
            for mode, strategy in product(("default", "tuned"), STRATEGIES):
                budget = (8, 12, 16, 24)[(seed + STRATEGIES.index(strategy)) % 4]
                with self.subTest(seed=seed, mode=mode, strategy=strategy, budget=budget):
                    options = dict(order_strategy=strategy, schedule_mode=mode, max_regs=budget,
                                   pressure_retry=True, spill=True, rematerialize=True)
                    s = Session(k, **options)
                    self.assertLessEqual(s.compiled.allocation.usage["R"], budget)
                    self.assertEqual(run(s, expected, LANES, inputs=(data,)), expected)
                    peak = s.dispatch({"op": "live", "peak": "R"})
                    self.assertTrue(peak["ok"], peak.get("error"))
                    self.assertEqual(peak["peak"], max(peak[p]["pressure"]["R"]
                                                       for p in ("before", "write", "after")))
                    changes = [{"op": "select", "id": i.id, "choice": 1}
                               for i in s.kernel.instructions if i.alternatives]
                    edits = [*changes, {"op": "options", "reuse": seed % 2 == 0},
                             {"op": "order", "strategy": "pressure"}]
                    trial, = s.dispatch({"op": "preview", "ids": [], "candidates": [edits]})["candidates"]
                    self.assertTrue(trial["ok"], trial.get("error"))
                    patch = {"op": "apply", "base": s.revision, "edits": edits, "ids": []}
                    self.assertEqual(s.dispatch(patch), trial)
                    self.assertEqual(run(s, expected, LANES, inputs=(data,)), expected)


if __name__ == "__main__":
    unittest.main()
