"""Four-warp BF16 GEMM, shared ring rollover and register tile edits."""
from random import Random
import unittest

from experiments.sm120_schedule.bf16_4warp import gemm, versions
from sassllvm import select_ir
from sassllvm.editor import Session
from test_bf16_hgemm import matrices
from test_codegen_gpu import GPU, launch, pack


def gather(m, n, k):
    """One nonzero per A row selects an exact, identifiable row of B."""
    rng = Random(123 + k)
    rows = [(i * 79 + k - 1) % k for i in range(m)]
    a = [0] * (m * k)
    for i, p in enumerate(rows):
        a[i * k + p] = 0x3f80  # BF16 1.0
    b = pack("H", [0x3c80 + (rng.getrandbits(16) & 0x83ff) for _ in range(k * n)])
    c = b"".join(b[2 * j * n:2 * (j + 1) * n] for j in rows)
    return c, pack("H", a), b


class FourWarpGemm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = {s: versions(s, "tuned") for s in (1, 2, 3)}

    def test_contract(self):
        self.assertEqual(gemm.grid(256, 384, 32), (3, 2))
        for dims in ((0, 128, 32), (128, 128, 0), (64, 128, 32), (128, 160, 64),
                     (128, 128, 48), (65536, 65536, 32), (128 * 65536, 128, 32)):
            with self.assertRaises(ValueError):
                gemm.grid(*dims)
        for s in (0, 4, 2.0):
            with self.assertRaises(ValueError):
                gemm.source(s)

    def test_control_flow_and_epilogue(self):
        for s, (base, pinned, _) in self.images.items():
            for image in (base, pinned):
                with self.subTest(stages=s, pinned=image is pinned):
                    image.machine.verify_schedule(latency_profile=image.latency_profile)
                    header, setup, loop, out = image.sass.split("#def_label")
                    self.assertIn(f"SHARED({max(2, s) * 16384})", header)
                    self.assertEqual(setup.count("LDGDEPBAR"), s - 1)
                    self.assertEqual(setup.count("LDGSTS.E.BYPASS.128"), 8 * (s - 1))
                    self.assertEqual(loop.count("LDGSTS.E.BYPASS.128"), 8)
                    self.assertEqual(loop.count(".ZFILL"), 8 if s > 1 else 0)
                    self.assertEqual(loop.count("LDGDEPBAR"), 1)
                    self.assertEqual(loop.count("LDSM.16.M88.4"), 8)
                    self.assertEqual(loop.count("LDSM.16.MT88.4"), 8)
                    self.assertEqual(loop.count("HMMA.16816.F32.BF16"), 64)
                    if s > 1:
                        wait = f"DEPBAR.LE SB0, {s-2:#x}"
                        self.assertLess(setup.index(wait), setup.index("BAR.SYNC"))
                        self.assertLess(setup.index("BAR.SYNC"), setup.index("LDSM."))
                        before, after = loop.split(wait)
                        self.assertLess(before.index("LDGDEPBAR"), before.index("HMMA."))
                        self.assertLess(after.index("BAR.SYNC"), after.index("LDSM."))
                        for half in (before, after):
                            self.assertEqual(half.count("LDSM."), 8)
                            self.assertEqual(half.count("HMMA."), 32)
                        self.assertLess(out.index("DEPBAR.LE SB0, 0x0"), out.index("BAR.SYNC"))
                    else:
                        self.assertLess(loop.index("DEPBAR.LE SB0, 0x0"), loop.index("LDSM."))
                    # A normal SB0 request would prematurely drain the copy queue.
                    for inst in image.machine.instructions:
                        self.assertNotIn(0, inst.controls["req_bits"])
                        if inst.mnemonic == "LDGDEPBAR":
                            self.assertEqual(inst.controls["wr_sb"], 0)
                    self.assertEqual(out.count("F2FP.BF16.F32.PACK_AB"), 64)
                    self.assertEqual(out.count("STSM.16.M88.4"), 16)
                    self.assertLess(out.rindex("STSM."), out.rindex("BAR.SYNC"))
                    self.assertLess(out.rindex("BAR.SYNC"), out.index("LDS.128"))
                    self.assertEqual(out.count("LDS.128"), 16)
                    self.assertEqual(out.count("STG.E.128"), 16)
                    self.assertNotIn(" MOV ", out)
                    self.assertEqual(image.allocation.frame_size, 0)
                    self.assertFalse(image.allocation.spills)

    def test_physical_tiles(self):
        for stages, (original, edited, patch) in self.images.items():
            with self.subTest(stages=stages):
                a = edited.allocation
                loop = a.kernel.blocks[1]
                mmas = [i for i in loop.instructions if i.origin == "MMA"]
                self.assertEqual(len(mmas), 64)
                for i in mmas:
                    self.assertEqual(a.bindings[i.defs[0]], a.bindings[i.uses[-1]])
                bases = [a.bindings[i.defs[0]] for i in mmas]
                self.assertEqual(sorted(bases), sorted(list(range(0, 128, 4)) * 2))
                self.assertEqual(len(patch["edits"]), 128 if stages == 1 else 160)
                self.assertLessEqual(edited.sass.split("#def_label")[2].count(" MOV "), 2)
                self.assertEqual(original.allocation.pressure["R"], a.pressure["R"])
                self.assertLessEqual(a.usage["R"], 216)
                self.assertEqual(sum("Rb" in i.reuse_slots for i in edited.machine.instructions
                                     if i.mnemonic == "HMMA"), 48)

    def test_replay(self):
        _, edited, patch = self.images[3]
        replay = Session(select_ir(gemm.source()), schedule_mode="tuned", order_strategy="default")
        result = replay.dispatch(patch)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(replay.compiled.cubin, edited.cubin)

    def check_outputs(self, m, n, k, reference):
        c, a, b = reference(m, n, k)
        guard = b"\xa5" * 256
        args = [b"\xcd" * len(c) + guard, a + guard, b + guard, n, k]
        for stages, (base, pinned, _) in self.images.items():
            for image in (base, pinned):
                with self.subTest(m=m, n=n, k=k, stages=stages, pinned=image is pinned):
                    result = launch(image, args, grid=gemm.grid(m, n, k), block=128)
                    self.assertEqual(result, [c + guard, a + guard, b + guard])

    @GPU
    def test_pipeline_fill_rollover_and_drain(self):
        for k in (32, 64, 96, 128, 160, 224):
            self.check_outputs(256, 384, k, gather)
        self.check_outputs(128, 128, 4096, gather)

    @GPU
    def test_finite_bf16_bits(self):
        # Full mantissas and mixed signs. Compare every element against the
        # sequential k16 tensor-core model, including final BF16 ties to even.
        self.check_outputs(128, 128, 128, matrices)


if __name__ == "__main__":
    unittest.main()
