"""Seeded scoreboard allocation and timing on sm120 Machine IR."""
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import ScoreboardStream, import_sass


def stalls(f):
    return tuple(i.controls["stall"] for i in f.instructions)


class RandomizationTests(unittest.TestCase):
    def check_snapshot(self, source, seed, **kwargs):
        result = source.randomize_schedule(seed=seed, **kwargs)
        result.verify_schedule(latency_profile=kwargs.get("latency_profile"))
        self.assertEqual(source.blocks, result.blocks)
        for block in source.blocks:
            self.assertEqual(sum(stalls(result)[pc] for pc in block.instructions),
                             sum(stalls(source)[pc] for pc in block.instructions))
        mask = (15 if kwargs.get("stalls", True) else 0) | (16 if kwargs.get("end_groups", True) else 0)
        for (lo, hi), (lo2, hi2) in zip(source.encode(), result.encode(), strict=True):
            self.assertEqual(lo, lo2)
            self.assertFalse((hi ^ hi2) & ~(mask << 41))
        return result

    def test_reproducible_splits(self):
        f = import_sass("IADD R8,PT,R10,R11; NOP; NOP; FADD R9,R8,R12;").schedule()
        before = f.encode()
        state = random.getstate()
        self.assertEqual(f.randomize_schedule(seed=0).encode(), f.randomize_schedule(seed=0).encode())
        splits = {stalls(self.check_snapshot(f, seed))[:3] for seed in range(96)}
        self.assertEqual(splits, {(a, b, 6-a-b) for a in range(1, 5) for b in range(1, 6-a)})
        self.assertEqual(before, f.encode())
        self.assertEqual(state, random.getstate())

    def test_separate_fields_and_limits(self):
        f = import_sass("ISETP.EQ.AND P0,PT,R8,R9,PT; NOP; @P0 MOV R0,R1; ERRBAR;").schedule()
        for field in ("stalls", "end_groups"):
            encodings = set()
            for seed in range(12):
                g = self.check_snapshot(f, seed, **{field: False})
                self.assertEqual(g.instructions[-1].controls, f.instructions[-1].controls)
                for inst in g.instructions:
                    if inst.controls["stall"] > 11:
                        self.assertEqual(inst.controls["yield_val"], 1)
                encodings.add(tuple(g.encode()))
            self.assertGreater(len(encodings), 1)

    def test_reuse_and_profile(self):
        profile = Path(__file__).resolve().parents[2] / "assembler/latencies/sm120.raw-gap-rules.json"
        f = import_sass("IADD3 R8,PT,PT,R10,R11,R12; IADD3 R9,PT,PT,R10,R8,R12;"
                        "FFMA R1,R2,R3,R4; NOP; FFMA R5,R1,R3,R4;").schedule(
                            reuse=True, latency_profile=profile)
        self.assertEqual(stalls(f)[0], 4)
        self.assertTrue(f.instructions[2].reuse_mask)
        for seed in range(10):
            g = self.check_snapshot(f, seed, latency_profile=profile)
            self.assertEqual(g.instructions[2].controls["yield_val"], 0)
            self.assertEqual(stalls(g)[0], 4)

    def test_cfg_and_claims(self):
        stream = ScoreboardStream("copies", ((1, "wr_sb"), (3, "wr_sb")), (4,))
        functions = [
            import_sass("IADD R8,PT,R10,R11; #def_label(marker) NOP; FADD R9,R8,R12;"),
            import_sass("""
              #def_label(head) @P0 BRA #label(right);
              LDGDEPBAR; BRA #label(join);
              #def_label(right) LDGDEPBAR;
              #def_label(join) DEPBAR.LE SB2, UR4, {3};
              @P1 BRA #label(head); EXIT;
            """, scoreboard_streams=[stream]),
            import_sass("""
              #def_label(loop) LDG.E R8,[{R2,R3}]; IADD R9,PT,R8,R4;
              @P0 BRA #label(join); FFMA R9,R8,R1,R2; NOP;
              #def_label(join) MOV R4,R9; @P1 BRA #label(loop); EXIT;
            """),
            import_sass("FENCE.VIEW.ASYNC.S; SYNCS.EXCH.64 URZ,[UR9],UR4; MEMBAR.ALL.CTA;",
                        completion_waits={1: [[0, "wr_sb"]], 2: [[1, "wr_sb"]]}),
        ]
        for function in functions:
            f = function.schedule()
            for seed in range(12):
                self.check_snapshot(f, seed)
                sampled = function.schedule(scoreboard_seed=seed, scoreboard_count=2)
                sampled.verify_schedule()
                if function.scoreboard_streams:
                    self.assertEqual(sampled.instructions[1].controls["wr_sb"], f.instructions[1].controls["wr_sb"])
                    self.assertEqual(sampled.instructions[4].slots, f.instructions[4].slots)

    def test_scoreboard_pool_and_sharing(self):
        f = import_sass("LDG.E R8,[{R2,R3}]; LDG.E R9,[{R2,R3}+128]; "
                        "MOV R10,R8; MOV R11,R9;")
        before = f.schedule().encode()
        state = random.getstate()
        seen, colors = set(), set()
        for seed in range(64):
            g = f.schedule(scoreboard_seed=seed, scoreboard_count=1)
            g.verify_schedule()
            self.assertEqual(g.encode(), f.schedule(scoreboard_seed=seed, scoreboard_count=1).encode())
            a, b, c, d = [i.complete_controls() for i in g.instructions]
            self.assertEqual(a.wr_sb, b.wr_sb)
            colors.add(a.wr_sb)
            seen.add((a.wr_sb in b.req_bits, a.wr_sb in c.req_bits, a.wr_sb in d.req_bits))
        self.assertIn((False, True, False), seen)  # different deadlines, drained together
        self.assertIn((True, False, True), seen)  # reclaim
        self.assertIn((True, True, False), seen)  # second wait moved up
        self.assertEqual(colors, set(range(6)))
        self.assertEqual(random.getstate(), state)
        self.assertEqual(f.schedule().encode(), before)

    def test_protocol_reservation_and_first_access(self):
        stream = ScoreboardStream("copies", ((0, "wr_sb"),), (4,))
        f = import_sass("LDGDEPBAR; LDC R8,c[0x0][0x380]; NOP; MOV R9,R8; DEPBAR.LE SB2,0x0;",
                        scoreboard_streams=[stream])
        choices = set()
        for seed in range(48):
            g = f.schedule(scoreboard_count=1, scoreboard_seed=seed)
            g.verify_schedule()
            commit, load, _, access, _ = [i.complete_controls() for i in g.instructions]
            self.assertEqual(commit.wr_sb, 2)
            self.assertIn(load.wr_sb, access.req_bits)
            choices.add(load.wr_sb)
        self.assertEqual(choices, set(range(6)) - {2})
        g = f.schedule(scoreboard_seed=0, scoreboard_pool=(2, 5))
        self.assertEqual(g.instructions[0].controls["wr_sb"], 2)
        self.assertEqual(g.instructions[1].controls["wr_sb"], 5)

    def test_dual_claims_and_limits(self):
        f = import_sass("LDG.E R8,[{R2,R3}]; MOV R2,R4; MOV R9,R8;")
        for count in range(2, 7):
            g = f.schedule(scoreboard_seed=45, scoreboard_count=count)
            g.verify_schedule()
            a, b, c = [i.complete_controls() for i in g.instructions]
            self.assertNotEqual(a.wr_sb, a.rd_sb)
            self.assertIn(a.rd_sb, b.req_bits)
            self.assertIn(a.wr_sb, b.req_bits | c.req_bits)
        with self.assertRaisesRegex(ValueError, "no scoreboard"):
            f.schedule(scoreboard_seed=7, scoreboard_count=1)
        for count in (0, 7, True):
            with self.assertRaisesRegex(ValueError, "count"):
                f.schedule(scoreboard_seed=7, scoreboard_count=count)
        with self.assertRaisesRegex(TypeError, "seed"):
            f.schedule(scoreboard_seed=1.5)
        for pool in ((), (2, 2), (0, 6), (-1, 4), (True, 4)):
            with self.assertRaisesRegex(ValueError, "pool"):
                f.schedule(scoreboard_seed=0, scoreboard_pool=pool)
        g = f.schedule(scoreboard_seed=3, scoreboard_pool=(0, 5))
        c = g.instructions[0].complete_controls()
        self.assertEqual({c.wr_sb, c.rd_sb}, {0, 5})

    def test_opaque_code_and_invalid_inputs(self):
        f = import_sass("CALL.ABS.NOINC {R14,R15}; EXIT; MOV R1,R2;[7:7:{}:4:0]").schedule()
        for seed in range(8):
            self.assertEqual(self.check_snapshot(f, seed).encode()[-1], f.encode()[-1])
        with self.assertRaisesRegex(ValueError, "missing controls"):
            import_sass("NOP;").randomize_schedule(seed=0)
        with self.assertRaisesRegex(ValueError, "requires"):
            import_sass("IADD R1,PT,R2,R3;[7:7:{}:1:0] MOV R4,R1;[7:7:{}:1:0]").randomize_schedule(seed=0)


if __name__ == "__main__":
    unittest.main()
