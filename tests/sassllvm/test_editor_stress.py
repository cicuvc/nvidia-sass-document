"""Optional differential test of coordinated edits on a real sm_120 device."""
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
from sassllvm.ordering import dependencies, order
from test_editor_gpu import EXAMPLES, run


def _shuffle(kernel, rng):
    """Express a random topological permutation as a batch of stable-ID moves."""
    for block in kernel.blocks:
        sites = [inst.id for inst in block.instructions]
        remaining = {i: set() for i in sites}
        for edge in dependencies(block):
            remaining[edge.after].add(edge.before)
        for n in range(len(sites)):
            next_id = rng.choice([i for i, deps in remaining.items() if not deps])
            del remaining[next_id]
            for deps in remaining.values():
                deps.discard(next_id)
            if sites[n] != next_id:
                yield {"op": "move", "id": next_id, "before": sites[n]}
                sites.insert(n, sites.pop(sites.index(next_id)))


def _patch(kernel, rng):
    yield from _shuffle(kernel, rng)
    for i in kernel.instructions:
        if i.alternatives:
            yield {"op": "select", "id": i.id, "choice": rng.randrange(len(i.alternatives) + 1)}
    pointer = rng.choice([v for v, r in kernel.regs.items() if r.file == "R" and r.width == 2])
    yield {"op": "pin", "reg": pointer, "base": rng.randrange(16, 64, 2)}
    yield {"op": "reserve", "file": "R", "words": rng.sample(range(8), 2)}
    anchor = rng.choice(kernel.instructions).id
    yield {"op": "insert", "id": "pad", "before": anchor, "sass": "NOP;" * rng.randint(1, 3)}


def _case(name):
    if name == "inline":
        return dict(block=1, scalars=(0x80000001, 13), expected=struct.pack("<I", 112))
    if name == "loop":
        seq = [0, 1]
        for _ in range(62):
            seq.append((seq[-1] + seq[-2]) & 0xffffffff)
        return dict(block=64, expected=struct.pack("<64I", *seq))
    x = struct.pack("<256f", *(3 * i + 7 for i in range(256)))
    y = struct.pack("<256f", *(-2 * i for i in range(256)))
    expected = struct.pack("<225f", *(i + 7 for i in range(225))) + b"\xa5" * (31 * 4)
    return dict(grid=4, block=64, scalars=(225,), inputs=(x, y), expected=expected)


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == os.environ.get("SASSLLVM_STRESS") == "1",
                     "set SASSLLVM_GPU=1 and SASSLLVM_STRESS=1 for randomized GPU edits")
class EditMatrix(unittest.TestCase):
    def test_patches(self):
        for name in ("vadd", "loop", "inline"):
            kernel = order(select_ir((EXAMPLES / f"{name}.ll").read_bytes()))
            case = _case(name)
            for mode, banks, reuse, seed in product(("default", "tuned"), (True, False),
                                                   (True, False), range(8)):
                with self.subTest(kernel=name, mode=mode, banks=banks, reuse=reuse, seed=seed):
                    options = dict(schedule_mode=mode, bank_aware=banks, reuse=reuse)
                    session = Session(kernel, **options)
                    edits = list(_patch(kernel, Random(seed)))
                    req = {"op": "apply", "base": session.revision, "edits": edits, "ids": []}
                    result = session.dispatch(req)
                    self.assertTrue(result["ok"], result.get("error"))
                    self.assertEqual(run(session, **case), case["expected"])
                    replay = Session(kernel, **options)
                    replayed = replay.dispatch(session.dispatch({"op": "patch"})["patch"])
                    self.assertEqual(replayed["revision"], result["revision"])
                    self.assertEqual(replay.compiled.cubin, session.compiled.cubin)


if __name__ == "__main__":
    unittest.main()
