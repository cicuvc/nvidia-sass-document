"""Structured CFG generation and cross-block hazard checks. Add --gpu for sm120."""
from collections import Counter
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe_schedule_fuzz as fuzz
from probe_schedule_fuzz import flow


def example(seed, shape, **kwargs):
    return fuzz.generate(seed, 8, 4, .3, .25, .7, cfg=shape, **kwargs)


class FlowTests(unittest.TestCase):
    def test_shapes_and_masks(self):
        coverage = Counter()
        for seed in range(42):
            case = example(seed, "mixed")
            self.assertEqual(case, example(seed, "mixed"))
            plan = case.cfg
            if not plan.trips:
                coverage[plan.shape, plan.mask] += 1
            f = fuzz.import_sass("\n".join(case.body))
            self.assertEqual(len(f.instructions), len(case.body))
            backedges = [(i.id, e.target) for i in f.instructions for e in i.edges
                         if e.target is not None and e.target <= i.id]
            self.assertEqual(len(backedges), int(bool(plan.trips)))
            for inst in f.instructions:
                if inst.mnemonic == "BSYNC":
                    self.assertEqual([e.target for e in inst.edges], [inst.id+1])
            self.assertEqual(sum(i.mnemonic == "BSYNC" for i in f.instructions),
                             2 if plan.shape == "nested" else int(plan.shape != "loop"))
            f.schedule(reuse=True, scoreboard_seed=seed, scoreboard_count=2).verify_schedule()
        self.assertEqual(coverage, {(s, m): 1 for s in ("diamond", "if", "nested") for m in flow.MASKS})

    def test_missing_wait_on_join_or_loop(self):
        for shape, consumer in (("diamond", "MOV R218,R226"), ("loop", "IADD R220,PT,R220,R228"),
                                ("loop", "MOV R221,R228")):
            case = example(3, shape)
            f = fuzz.import_sass("\n".join(case.body)).schedule(reuse=True)
            if shape == "diamond":
                self.assertTrue(f.instructions[0].reuse_mask)
            lines = []
            found = False
            for line, inst in zip(case.body, f.instructions, strict=True):
                c = inst.complete_controls()
                if consumer in line:
                    self.assertTrue(c.req_bits)
                    c.req_bits = set()
                    found = True
                lines.append(line + fuzz._bracket(c))
            self.assertTrue(found)
            with self.assertRaisesRegex(ValueError, "missing req"):
                fuzz.import_sass("\n".join(lines)).verify_schedule()

    def test_mma_only_in_reconverged_loop(self):
        for shape in flow.SHAPES:
            case = example(2, shape, tensor_rate=1)
            self.assertEqual(case.cfg.mma, shape in ("loop", "loop-if"))
            if case.cfg.mma:
                case.body = fuzz.padded_body(case.body)
                f = fuzz.import_sass("\n".join(case.body)).schedule()
                pc = next(i for i, line in enumerate(case.body) if "R232,R233" in line)
                self.assertIn("@P5 BRA", case.body[pc+1])
                short = [i.complete_controls() for i in f.instructions]
                short[pc].stall = 1
                lines = [line + fuzz._bracket(c) for line, c in zip(case.body, short, strict=True)]
                with self.assertRaisesRegex(ValueError, "requires"):
                    fuzz.import_sass("\n".join(lines)).verify_schedule()
        self.assertFalse(example(2, "loop", tensor_rate=1, tensor_ops=["imma"]).cfg.mma)

    def test_uniform_header_aliases_latch(self):
        case = example(2, "loop", cfg_uniform_loop=True, tensor_rate=1)
        self.assertGreater(case.cfg.trips, 1)
        self.assertIn("BRA.U.ANY", "\n".join(case.body))
        f = fuzz.import_sass("\n".join(fuzz.padded_body(case.body)))
        g = f.schedule(cfg_scoreboards="bounded", scoreboard_pool=(0, 5))
        counts = flow.scoreboard_counts(g, case.cfg)
        self.assertEqual(counts["backedge"], 1)
        self.assertEqual(counts["latch_to_header"], 1)
        self.assertEqual(counts["multi_trip_backedge"], 1)
        latch = next(i for i, line in enumerate(case.body) if "BREV R228" in line)
        header_sb = g.instructions[0].controls["wr_sb"]
        self.assertEqual(header_sb, g.instructions[latch].controls["wr_sb"])
        self.assertNotIn(header_sb, g.instructions[0].controls["req_bits"])
        for lane in range(32):
            word, = struct.unpack_from("<I", case.inputs, 4*lane)
            self.assertEqual(case.cfg.expected(case.inputs, lane)[6], word*case.cfg.trips & 0xffffffff)
        for shape in ("diamond", "if", "nested", "lane-loop"):
            self.assertEqual(example(2, shape), example(2, shape, cfg_uniform_loop=True))

    def test_same_seed_policy_pair(self):
        cases = [example(2, "loop", cfg_uniform_loop=True), example(3, "diamond", cfg_mask="half")]
        kwargs = dict(randomize=1, randomize_fields="all", sb_count=2)
        images, spans, stats = fuzz.build(cases, 8, ["scheduled"], cfg_scoreboards="both", **kwargs)
        default, baseline, _ = fuzz.build(cases, 8, ["scheduled"], **kwargs)
        self.assertEqual(spans, baseline)
        self.assertEqual(len(images), 5)
        for name in default:
            self.assertEqual(default[name].encoded, images[name].encoded)
        self.assertEqual(stats["cfgsb.conservative.shared"], 0)
        self.assertGreater(stats["cfgsb.bounded.cross_block"], 0)
        self.assertGreater(stats["cfgsb.bounded.cross_block_cases"], 0)
        self.assertGreaterEqual(stats["cfgsb.bounded.cross_block_schedules"],
                                stats["cfgsb.bounded.cross_block_cases"])
        self.assertEqual(stats["cfgsb.conservative.claims"], stats["cfgsb.bounded.claims"])
        net = stats["cfgsb.req_removed"] - stats["cfgsb.req_added"]
        self.assertGreater(net, 0)
        self.assertEqual(stats["cfgsb.conservative.req"] - stats["cfgsb.bounded.req"], net)

    def test_host_oracle_and_snapshot_offsets(self):
        cases = [example(0, "if", cfg_mask="even", memory=True), example(5, "lane-loop", memory=True)]
        rows = len(fuzz.outputs(8, True, True))
        data = bytearray(len(cases)*rows*fuzz.ROW)
        for index, case in enumerate(cases):
            for lane in range(32):
                values = case.cfg.expected(case.inputs, lane)
                self.assertEqual(len(values), len(flow.ROWS))
                if index == 0:
                    self.assertEqual(values[0], int(lane % 2 == 0))
                    self.assertEqual(values[-1], lane + 1 if not lane % 2 else flow.UNTOUCHED)
                else:
                    self.assertEqual(values[1], lane % 8 + 1)
                for i, value in enumerate(values):
                    row = index*rows + len(fuzz.outputs(8)) + i
                    struct.pack_into("<I", data, row*fuzz.ROW + lane*4, value)
        self.assertIsNone(fuzz.check_cfg_reference(data, cases, 8))
        data[(rows + len(fuzz.outputs(8)) + 1)*fuzz.ROW + 31*4] ^= 1
        diff = fuzz.check_cfg_reference(data, cases, 8)
        self.assertEqual((diff["case"], diff["register"], diff["lane"]), (1, "cfg.trips", 31))


def gpu():
    cases = [example(i, "mixed", tensor_rate=1, memory=True) for i in range(6)]
    cases.extend(example(6+i, "diamond", memory=True, cfg_mask=m) for i, m in enumerate(flow.MASKS))
    cases.extend(example(13+i, shape, memory=True, tensor_rate=1, cfg_uniform_loop=True)
                 for i, shape in enumerate(("loop", "loop-if")))
    images, _, stats = fuzz.build(cases, 8, fuzz.MODES, randomize=1, randomize_fields="all",
                                   sb_count="mixed", cfg_scoreboards="both")
    assert stats["cfg.mma"] == 4 and stats["cfg.uniform_loop"] == 2
    assert stats["cfgsb.conservative.shared"] == 0 and stats["cfgsb.bounded.backedge"] > 0
    inputs = b"".join(c.inputs for c in cases)
    diff = fuzz.compare_cfg(images, cases, 8, 3, inputs, {}, 60)
    assert diff is None, diff
    print("CFG GPU checks passed for all shapes, branch masks, HMMA backedges and memory snapshots")


if __name__ == "__main__":
    if "--gpu" in sys.argv:
        sys.argv.remove("--gpu")
        gpu()
    unittest.main()
