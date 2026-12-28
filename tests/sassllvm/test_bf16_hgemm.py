"""One-warp BF16 GEMM with a real K recurrence, direct exit and LCSSA exit."""
from itertools import product
from random import Random
import unittest

from sassllvm import compile_ir, select_ir
from sassllvm.pipeline import compile_kernel, retain_sites
from test_codegen_gpu import EXAMPLES, GPU, launch, pack
from tools.hmma_model import fda


def gemm(lcssa=False):
    src = (EXAMPLES / "bf16_hgemm.ll").read_text()
    if not lcssa:
        return src
    prefix, label, store = src.partition("\nstore:\n")
    for i in range(4):
        store = store.replace(f"%d{i}", f"%out{i}")
    forwards = "".join(f"  %out{i} = phi float [%d{i}, %loop]\n" for i in range(4))
    return prefix + label + forwards + store


def matrices(m, n, k):
    """Random finite BF16 inputs and sequential HMMA rounding, including ties."""
    rng = Random(1234 + k)

    def values(count):
        return [(rng.getrandbits(16) & 0x83ff) + (121 << 7) for _ in range(count)]

    a, b = values(m*k), values(k*n)
    c = []
    for i, j in product(range(m), range(n)):
        acc = 0
        for p in range(0, k, 16):
            acc = fda(acc, a[i*k+p:i*k+p+16], b[p*n+j:(p+16)*n+j:n], "bf16")
        c.append((acc + 0x7fff + ((acc >> 16) & 1)) >> 16)
    return [pack("H", xs) for xs in (c, a, b)]


class BF16Gemm(unittest.TestCase):
    def test_k_loop_and_output_words(self):
        for lcssa, strategy in product((False, True), ("default", "source", "pressure")):
            with self.subTest(lcssa=lcssa, strategy=strategy):
                image = compile_ir(gemm(lcssa), schedule_mode="tuned", order_strategy=strategy)
                image.machine.verify_schedule(latency_profile=image.latency_profile)
                _, _, loop, store = image.sass.split("#def_label")
                self.assertLessEqual(loop.count(";["), 19)
                self.assertEqual(loop.count("HMMA.16816.F32.BF16"), 1)
                self.assertNotIn("MOV ", loop + store)
                self.assertEqual(store.count("F2FP.BF16.F32.PACK_AB"), 2)
                a = image.allocation
                self.assertFalse(a.spills)
                mma, = [i for i in a.kernel.instructions if i.origin == "MMA"]
                base = a.bindings[mma.defs[0]]
                self.assertEqual(base % 4, 0)
                self.assertEqual(a.bindings[mma.uses[-1]], base)
                pairs = [a.bindings[i.defs[0]] for i in a.kernel.instructions if i.origin == "PACK2"]
                self.assertEqual(sorted(pairs), [base, base+2])

    def test_agent_overrides(self):
        kernel = select_ir(gemm())
        loop = kernel.blocks[1].instructions
        mma, = [i for i in loop if i.origin == "MMA"]
        save, = [i for i in loop if i.copy and i.uses == mma.defs]
        word = next(i for i in loop if i.origin == "WORD4")
        result, snapshot, lane = mma.defs[0], save.defs[0], word.defs[0]
        # One word can be constrained independently, even when treating its
        # location as the base of a full tuple would violate a hard limit.
        cases = [({result: 12, snapshot: 12, lane: 22}, {}),
                 ({lane: 22}, {}),
                 ({lane: 20}, dict(reserved={"R": (23,)})),
                 ({lane: 28}, dict(max_regs=30))]
        for pins, opts in cases:
            with self.subTest(pins=pins, opts=opts):
                image = compile_kernel(kernel, pins=pins, **opts)
                a = image.allocation
                self.assertEqual({v: a.bindings[v] for v in pins}, pins)
                self.assertIn(word.id, image.ids)
                self.assertNotIn(save.id, image.ids)
                self.assertEqual(a.copy_aliases[result], snapshot)
                self.assertEqual(sum(v == snapshot for v, _ in a.word_aliases.values()), 5)
        for site in (word.id, save.id):
            self.assertIn(site, compile_kernel(retain_sites(kernel, {site})).ids)

    @GPU
    def test_bf16_bits(self):
        images = [
            compile_ir(gemm()),
            compile_ir(gemm(True), schedule_mode="tuned", order_strategy="source"),
            compile_ir(gemm(), schedule_mode="tuned", max_regs=18, rematerialize=True, spill=True),
        ]
        self.assertTrue(images[-1].allocation.spills)
        guard = b"\xa5" * 128
        for m, n, k in ((16, 8, 16), (32, 24, 80), (16, 8, 1024)):
            c, a, b = matrices(m, n, k)
            for index, image in enumerate(images):
                with self.subTest(m=m, n=n, k=k, index=index):
                    args = [b"\xce" * len(c) + guard, a + guard, b + guard, n, k]
                    result = launch(image, args, block=32, grid=(n//8, m//16))
                    self.assertEqual(result, [c + guard, a + guard, b + guard])


if __name__ == "__main__":
    unittest.main()
