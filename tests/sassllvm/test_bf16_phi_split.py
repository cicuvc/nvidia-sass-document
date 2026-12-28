"""The three-stage pipeline carries read.next and the old read slot."""
import unittest

from experiments.sm120_schedule.bf16_4warp import gemm, pin_tiles
from sassllvm import compile_ir, compile_kernel, select_ir
from sassllvm.editor import Session
from sassllvm.editor_validation import Executor, ValidationError, find_semu
from test_bf16_4warp import gather, gather_case, matrices
from test_codegen_gpu import GPU, launch


class RingSlots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        session = Session(select_ir(gemm.source(3), zero_pairs=True), order_strategy="default",
                          schedule_mode="tuned")
        cls.k, cls.base = session.kernel, session.compiled
        result = session.dispatch(dict(op="apply", base=session.revision,
                                       edits=[dict(op="options", phi_split=True)]))
        if not result["ok"]:
            raise AssertionError(result["error"])
        cls.split = session.compiled
        cls.pins = {e["reg"]: e["base"] for e in pin_tiles(cls.k)}
        cls.pinned = compile_kernel(cls.k, pins=cls.pins, schedule_mode="tuned", phi_split=True)
        cls.prepared = compile_ir(gemm.source(3), zero_pairs=True, phi_split=True,
                                  schedule_mode="tuned", prepare=True)

    def test_old_value_preserved_during_compare(self):
        for image in (self.split, self.pinned, self.prepared):
            a = image.allocation
            split, = a.phi_splits
            loop = image.sass.split("#def_label")[2]
            self.assertEqual(loop.count(" MOV "), 1)
            self.assertEqual(loop.count(" HMMA."), 64)
            self.assertEqual(image.sass.count(" CS2R "), 64)
            self.assertEqual(a.bindings[split.current], a.bindings[split.incoming])
            self.assertEqual(a.bindings[split.save], a.bindings[split.target])
            self.assertEqual(a.frame_size, 0)
            self.assertFalse(a.spills)
            self.assertEqual(image.ids.index(split.save) + 1, image.ids.index(split.update))
            image.machine.verify_schedule(latency_profile=image.latency_profile)
        self.assertGreater(len(self.prepared.allocation.phi_splits[0].rewritten), 1)
        for v, base in self.pins.items():
            self.assertEqual(self.pinned.allocation.bindings[v], base)

        def body(c):
            ops = c.machine.instructions[c.machine.labels[self.k.blocks[1].id]:
                                         c.machine.labels[self.k.blocks[2].id]]
            return len(ops), sum(i.controls["stall"] for i in ops)

        base, optimized = body(self.base), body(self.split)
        self.assertEqual(base[0] - optimized[0], 1)
        self.assertLess(optimized[1], base[1])
        self.assertEqual(self.base.allocation.usage, self.split.allocation.usage)

    def test_dynamic_savings(self):
        try:
            find_semu()
        except ValidationError as exc:
            self.skipTest(str(exc))
        ks = (32, 96, 224)
        runner = Executor("semu", timeout=30, byte_budget=1 << 21)
        cases = runner.prepare(self.k, [gather_case(k) for k in ks])
        result = runner.run(self.k, self.base.cubin, self.split.cubin, cases)
        self.assertTrue(result["passed"], result)
        for k, row in zip(ks, result["cases"], strict=True):
            trace = row["simulation"]
            self.assertFalse(any(t["approximate"] for t in trace.values()))
            self.assertEqual(trace["baseline"]["dynamic_instructions"] -
                             trace["candidate"]["dynamic_instructions"], 4 * (k//32))

    @GPU
    def test_one_tile_rollover_and_long_reduction(self):
        for m, n, k, ref in ((256, 384, 32, gather), (256, 384, 224, gather),
                             (128, 128, 4096, gather), (128, 128, 128, matrices)):
            c, a, b = ref(m, n, k)
            guard = b"\xa5" * 256
            args = [b"\xcd"*len(c) + guard, a + guard, b + guard, n, k]
            for image in (self.split, self.pinned, self.prepared):
                result = launch(image, args, block=128, grid=gemm.grid(m, n, k))
                self.assertEqual(result, [c + guard, a + guard, b + guard])
