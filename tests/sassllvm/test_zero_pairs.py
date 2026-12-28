"""Bit-exact SRZ selection and PHI copies after tuple coloring on sm_120."""
from dataclasses import replace
import re
import unittest

from experiments.sm120_schedule.bf16_4warp import gemm, versions
from sassllvm import compile_ir, compile_kernel, select_ir
from sassllvm.editor import Session
from sassllvm.editor_validation import Executor, ValidationError, find_semu
from sassllvm.pipeline import retain_sites
from test_bf16_4warp import gather, matrices
from test_codegen_gpu import GPU, launch, pack
from test_tuple_phi import recurrence


def fill(ty, value):
    return f"""define void @fill(ptr %dst) {{
        store {ty} {value}, ptr %dst, align 16
        ret void
    }}"""


def loop(width):
    ir = re.sub(r"\b10[1-4]\b", "0", recurrence(width))
    kernel = select_ir(ir, zero_pairs=True)
    seed, = [i for i in kernel.instructions if i.origin == "ZERO_TUPLE"]
    edge, = [i for i in kernel.instructions if i.copy and i.uses == seed.defs]
    return kernel, seed, edge


class ZeroPairs(unittest.TestCase):
    def test_bit_patterns(self):
        for ty, value, count in (
            ("i64", "0", 1), ("double", "0.0", 1),
            ("<2 x i32>", "zeroinitializer", 1), ("<4 x float>", "zeroinitializer", 2),
            ("i32", "0", 0), ("double", "-0.0", 0), ("i64", "4294967296", 0),
            ("<4 x float>", "<float 0.0, float -0.0, float 0.0, float 0.0>", 0),
        ):
            with self.subTest(ty=ty, value=value):
                ir = fill(ty, value)
                self.assertNotIn("SRZ", compile_ir(ir).sass)
                image = compile_ir(ir, zero_pairs=True)
                self.assertEqual(image.sass.count(", SRZ;"), count)
                if count:
                    self.assertNotIn(" MOV", image.sass)
                image.machine.verify_schedule()
        with self.assertRaisesRegex(ValueError, "zero_pairs"):
            select_ir(fill("i64", "0"), zero_pairs=1)

    def test_coalesced_separate_and_retained(self):
        for width in (2, 4):
            kernel, seed, edge = loop(width)
            for base, lock, ops in ((32, False, []), (40, False, ["CS2R"] * (width//2)),
                                    (40, True, ["MOV"] * width)):
                pins = {seed.defs[0]: 32, edge.defs[0]: base}
                k = retain_sites(kernel, {edge.id}) if lock else kernel
                image = compile_kernel(k, pins=pins)
                self.assertEqual([op.mnemonic for op, site in
                                  zip(image.machine.instructions, image.ids, strict=True)
                                  if site == edge.id], ops)
                self.assertEqual(edge.id in image.allocation.coalesced, not ops)
                self.assertNotIn("SRZ", image.sass.split("#def_label")[2])

    def test_edited_seed(self):
        kernel, seed, edge = loop(2)
        entry, *rest = kernel.blocks
        # Retain the diagnostic origin while replacing the actual instruction.
        edited = replace(seed, text="MOV32I ${0:0}, 0x1; MOV32I ${0:1}, 0x2")
        insts = tuple(edited if i == seed else i for i in entry.instructions)
        k = replace(kernel, blocks=(replace(entry, instructions=insts), *rest))
        image = compile_kernel(k, pins={seed.defs[0]: 32, edge.defs[0]: 40})
        self.assertNotIn("SRZ", image.sass)
        self.assertIn("MOV R40, R32;", image.sass)

    @GPU
    def test_backedge_and_signed_zero(self):
        for width in (2, 4):
            k, seed, edge = loop(width)
            image = compile_kernel(k, pins={seed.defs[0]: 32, edge.defs[0]: 40})
            data = pack("I", range(1, 5*width+1))
            initial = bytes(4*width)
            self.assertEqual(launch(image, [b"\xff"*len(data), data]),
                             [initial + data[:-len(initial)], data])
        image = compile_ir(fill("double", "-0.0"), zero_pairs=True)
        self.assertEqual(launch(image, [b"\xff"*8]), [pack("d", [-0.0])])


class FourWarpZeros(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auto, cls.pinned, cls.patch = versions(3, "tuned", zero_pairs=True)

    def test_pairs_cover_only_accumulators(self):
        for image in (self.auto, self.pinned):
            a = image.allocation
            self.assertFalse(a.spills)
            self.assertLessEqual(a.usage["R"], 216)
            entry, loop, store = image.sass.split("#def_label")[1:]
            self.assertEqual(entry.count(" CS2R "), 64)
            self.assertNotIn(" MOV ", entry)
            self.assertNotIn("SRZ", loop + store)
            ops = image.machine.instructions
            pairs = [i for i in ops if i.mnemonic == "CS2R"]
            words = [n for i in pairs for file, n in i.writes if file == "GPR"]
            accum = {n for i in ops if i.mnemonic == "HMMA" for file, n in i.writes if file == "GPR"}
            self.assertEqual(len(accum), 128)
            self.assertEqual(sorted(words), sorted(accum))
            self.assertTrue(all(i.controls["wr_sb"] == 7 for i in pairs))
            image.machine.verify_schedule(latency_profile=image.latency_profile)

    def test_replay(self):
        replay = Session(select_ir(gemm.source(3), zero_pairs=True), schedule_mode="tuned",
                         order_strategy="default")
        result = replay.dispatch(self.patch)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(replay.compiled.cubin, self.pinned.cubin)

    def test_dynamic_savings(self):
        try:
            find_semu()
        except ValidationError as error:
            self.skipTest(str(error))
        base = compile_ir(gemm.source(3), schedule_mode="tuned")
        kernel = base.allocation.kernel
        vectors = []
        for k in (32, 224):
            c, a, b = gather(128, 128, k)
            vectors.append(dict(
                block=[128], buffers={"C": dict(size=len(c), fill=205),
                                      "A": dict(hex=a.hex(), readonly=True),
                                      "B": dict(hex=b.hex(), readonly=True)},
                args=[{"buffer": name} for name in "CAB"] + [{"int": 128}, {"int": k}],
                expected={"C": c.hex()}))
        runner = Executor("semu", timeout=30, byte_budget=1 << 20)
        result = runner.run(kernel, base.cubin, self.auto.cubin, runner.prepare(kernel, vectors))
        self.assertTrue(result["passed"], result)
        for row in result["cases"]:
            trace = row["simulation"]
            self.assertFalse(trace["candidate"]["approximate"])
            self.assertEqual(trace["baseline"]["dynamic_instructions"]
                             - trace["candidate"]["dynamic_instructions"], 4 * 64)

    @GPU
    def test_fill_rollover_and_mantissas(self):
        for m, n, k, ref in ((256, 384, 32, gather), (256, 384, 224, gather),
                             (128, 128, 128, matrices)):
            c, a, b = ref(m, n, k)
            for image in (self.auto, self.pinned):
                self.assertEqual(launch(image, [b"\xcd"*len(c), a, b, n, k],
                                        block=128, grid=gemm.grid(m, n, k)), [c, a, b])
