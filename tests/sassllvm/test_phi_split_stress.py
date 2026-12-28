"""Random order boundaries, pins and tight GPR windows on a finite recurrence."""
from collections import Counter
from dataclasses import replace
import os
from random import Random
import unittest

from sassllvm import compile_kernel
from sassllvm.allocation import AllocationError, RegisterPressureError
from sassllvm.model import Block
from sassllvm.phi_split import windows
from test_codegen_gpu import GPU, launch, pack
from test_phi_split import rotate


def cases(rng, trials):
    for iteration in range(trials):
        w = rng.choice((1, 2, 4))
        count = rng.choice((1, 1, 1, 2, 3, 4))
        k = rotate(w, count)
        entry, loop, done = k.blocks
        if rng.getrandbits(1):
            reads = tuple(i for i in loop.instructions if i.origin == "PHI"
                          and not i.defs[0].startswith(("cur.in", "prev.in")))
            rest = tuple(i for i in loop.instructions if i not in reads)
            split = rng.randint(0, len(rest) - 3)
            header = Block(loop.id, reads + rest[:split], ("latch",))
            latch = Block("latch", rest[split:], loop.successors)
            k = replace(k, blocks=(entry, header, latch, done))
        options = dict(reuse=bool(rng.getrandbits(1)), bank_aware=bool(rng.getrandbits(1)),
                       schedule_mode=rng.choice(("default", "tuned")),
                       scoreboards=rng.choice((None, "bounded", "grouped", "conservative")))
        if rng.getrandbits(1):
            options["reserved"] = {"R": sorted(rng.sample(range(w*count*5 + 5), rng.randint(0, 4)))}
        if rng.getrandbits(1):
            v = rng.choice(list(k.regs))
            if k.regs[v].file == "R":
                options["pins"] = {v: k.regs[v].width * rng.randrange(12)}
        if rng.getrandbits(1):
            options.update(max_regs=3*w*count + rng.randint(2, 12), spill=bool(rng.getrandbits(1)),
                           rematerialize=bool(rng.getrandbits(1)))
        n = rng.choice((1, 2, 3, 5, 9, 17, 93))
        variants = {}
        if iteration % 5 == 0:
            fixed = {s.header: rng.choice(pos).id for s, pos in windows(k, options.get("pins", {}), set())}
            if fixed:
                variants["fixed"] = dict(phi_saves=fixed)
        variants.update(base={}, auto=dict(phi_split=True))
        yield k, w, count, n, options, variants


@GPU
@unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "requires SASSLLVM_STRESS=1")
class PhiStress(unittest.TestCase):
    def test_mixed_constraints(self):
        stats = Counter()
        for idx, (k, width, count, n, options, variants) in enumerate(cases(Random(124391), 240)):
            outputs = []
            for j in range(count):
                for lane in range(width):
                    a, b = 1 + lane + 13*j, 9
                    for _ in range(n):
                        a, b = a + b + 7, a
                    outputs.append(2*b & 0xffffffff)
            expected, guard = pack("I", outputs), b"Z"*128
            baseline = None
            for variant, extra in variants.items():
                with self.subTest(case=idx, variant=variant):
                    try:
                        image = compile_kernel(k, **options, **extra)
                    except AllocationError as error:
                        # The random pin can land on a reservation. A pressure
                        # failure may become legal only after moving the save.
                        if variant == "base":
                            baseline = error
                        if variant == "auto" and baseline is None:
                            raise
                        stats[variant + "_rejected"] += 1
                        continue
                    if variant == "auto" and baseline:
                        self.assertIsInstance(baseline, RegisterPressureError)
                        stats["rescued"] += 1
                    a = image.allocation
                    for v, base in options.get("pins", {}).items():
                        self.assertEqual(a.bindings[v], base)
                    for s in a.phi_splits:
                        stats["multi"] += len(s.loop) > 1
                        stats["spilled"] += bool(a.spills)
                    image.machine.verify_schedule(latency_profile=image.latency_profile)
                    result = launch(image, [b"\xcd"*len(expected) + guard, n])
                    self.assertEqual(result, [expected + guard])
                    stats[variant] += 1
        self.assertGreater(stats["base"], 150)
        self.assertEqual(stats["auto"], stats["base"] + stats["rescued"])
        for key in ("rescued", "fixed", "multi", "spilled"):
            self.assertGreater(stats[key], 0, key)
