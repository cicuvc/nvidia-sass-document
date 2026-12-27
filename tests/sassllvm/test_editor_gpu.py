"""Replay selected-instruction patches from LLVM and execute on sm_120."""
import os
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.ordering import order


EXAMPLES = Path(__file__).resolve().parents[2] / "llvm-sass/examples"


def start(name, **options):
    return Session(order(select_ir((EXAMPLES / f"{name}.ll").read_bytes())), **options)


def run(session, expected, block, *, grid=1, inputs=(), scalars=()):
    mod = CudaModule(session.compiled.cubin)
    allocated = []
    try:
        for data in (bytes([0xa5]) * len(expected), *inputs):
            addr = mod.devmem_alloc(len(data))
            allocated.append(addr)
            mod.device_write(addr, data)
        mod.launch(session.kernel.name, grid=(grid,), block=(block,), args=[*allocated, *scalars])
        mod.synchronize()
        return bytes(mod.device_read(allocated[0], len(expected)))
    finally:
        for addr in allocated:
            mod.devmem_free(addr)


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
class EditorGPU(unittest.TestCase):
    def patched(self, session, edits):
        result = session.dispatch({"op": "apply", "base": session.revision, "edits": edits})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["verified"])
        return result

    def test_guarded_vector_add(self):
        options = dict(bank_aware=False, reuse=False)
        s = start("vadd", **options)
        n, total = 157, 192
        x = struct.pack(f"<{total}f", *(i - 30 for i in range(total)))
        y = struct.pack(f"<{total}f", *(2 * i for i in range(total)))
        expected = struct.pack(f"<{n}f", *(3 * i - 30 for i in range(n))) + b"\xa5" * (4 * (total - n))

        def check(session):
            self.assertEqual(run(session, expected, 64, grid=3, inputs=(x, y), scalars=(n,)), expected)

        check(s)
        add = next(i for i in s.kernel.instructions if i.origin == "FADD")
        tune = s.dispatch({"op": "tune", "id": add.id})
        best = tune["candidates"][0]
        self.assertTrue(best["ok"], best.get("error"))
        self.assertEqual(self.patched(s, best["edits"])["revision"], best["revision"])
        check(s)
        a, b = [i for i in s.kernel.instructions if i.effect == "load"]
        mad = next(i for i in s.kernel.instructions if i.origin == "IMAD")
        self.patched(s, [{"op": "select", "id": mad.id, "choice": 1},
                         {"op": "move", "id": b.id, "before": a.id},
                         {"op": "pin", "reg": a.uses[0], "base": 18}])
        check(s)
        replay = start("vadd", **options)
        result = replay.dispatch(s.dispatch({"op": "patch"})["patch"])
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(replay.compiled.cubin, s.compiled.cubin)
        check(replay)

    def test_backedge_and_phi_copies(self):
        a, b, sequence = 0, 1, []
        for _ in range(64):
            sequence.append(a)
            a, b = b, (a + b) & 0xffffffff
        expected = struct.pack("<64I", *sequence)
        s = start("loop")
        first, second = [i for i in s.kernel.instructions if i.origin == "IADD"]
        self.patched(s, [{"op": "move", "id": second.id, "before": first.id},
                         {"op": "pin", "reg": first.defs[0], "base": 17}])
        for n in range(1 + len(first.alternatives)):
            self.patched(s, [{"op": "select", "id": first.id, "choice": n}])
            self.assertEqual(run(s, expected, 64), expected)

    def test_inline_tie_edit(self):
        s = start("inline")
        asm = next(i for i in s.kernel.instructions if i.effect == "inline")
        final = next(i for i in s.kernel.instructions if i.origin == "IADD")
        self.patched(s, [{"op": "pin", "reg": asm.defs[0], "base": 11},
                         {"op": "select", "id": final.id, "choice": 1}])
        self.assertEqual(s.compiled.allocation.bindings[asm.uses[0]], 11)
        for a, b in [(0, 0), (7, 19), (0xffffffff, 3), (0x7ffffffd, 0xd0ada00f)]:
            expected = struct.pack("<I", ((a + b) * 8) & 0xffffffff)
            self.assertEqual(run(s, expected, 1, scalars=(a, b)), expected)


if __name__ == "__main__":
    unittest.main()
