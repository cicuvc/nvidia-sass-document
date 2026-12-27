"""Ordered async group waits on linear paths and across loop iterations."""
from collections import defaultdict, deque
from fractions import Fraction
import os
from pathlib import Path
from random import Random
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_groups import UnsupportedStream, ordered_groups
from sassllvm.editor_scenarios import _estimate
from sassllvm.editor_trace import _issues, timeline
from test_editor_timing import report


def simulate(trace, partial, table, loop):
    """Independent execution with explicit pending event times and integer cycles."""
    seen, queues, issue = {}, defaultdict(deque), 0
    for turn in range(1000):
        state = tuple((s, tuple(t - issue for t in queue)) for s, queue in sorted(queues.items()) if queue)
        if state in seen:
            start, earlier = seen[state]
            return Fraction(issue - start, turn - earlier)
        seen[state] = issue, turn
        for index, (stall, waits, claims) in enumerate(trace):
            for sb in waits:
                issue = max([issue, *queues.pop(sb, ())])
            if index in partial:
                sb, count = partial[index]
                while len(queues[sb]) > count:
                    issue = max(issue, queues[sb].popleft())
            for sb, name, _ in claims:
                queues[sb].append(issue + table[name])
            issue += stall
            for queue in queues.values():
                while queue and queue[0] <= issue:
                    queue.popleft()
        if not loop:
            return issue
    raise AssertionError("simulation did not reach a periodic state")


class OrderedGroups(unittest.TestCase):
    def test_partial_then_full_wait(self):
        table = {"LDGDEPBAR": 80}
        data = report("LDGDEPBAR; LDGDEPBAR; DEPBAR.LE SB2,1; DEPBAR.LE SB2,0;",
                      {"cold": table, "unknown": {}})
        path, = data["paths"]
        self.assertEqual(path["scenarios"]["unknown"]["missing"], ["LDGDEPBAR.wr_sb"])
        self.assertEqual(path["ordered_waits"], [dict(pc=2, sb=2, threshold=1, retired=1, retained=1)])
        trace = timeline(data, 0, "cold", table)
        first, second, partial, full = trace["rows"]
        self.assertEqual(partial["issue"], first["issue"] + 80)
        self.assertEqual([c["pc"] for c in partial["claims"]], [first["pc"]])
        self.assertEqual(partial["group_wait"]["deferred"][0]["pc"], second["pc"])
        self.assertEqual([c["pc"] for c in full["claims"]], [second["pc"]])
        self.assertEqual(full["wait_cycles"], 0)
        self.assertEqual(trace["cycles"], 88)
        skip = report("LDGDEPBAR; DEPBAR.LE SB2,1;", {"unknown": {}})
        self.assertEqual(timeline(skip, 0, "unknown", {})["wait_cycles"], 0)

    def test_carry_three_turns(self):
        table = {"LDGDEPBAR": 80}
        data = report("#def_label(loop) LDGDEPBAR; DEPBAR.LE SB0,3; @P0 BRA #label(loop); EXIT;",
                      {"cold": table})
        trace = timeline(data, 0, "cold", table)
        commit, wait, latch = trace["rows"]
        self.assertEqual(trace["cycles"], (80 + wait["stall"] + latch["stall"]) / 4)
        claim, = wait["claims"]
        self.assertTrue(claim["limiting"])
        self.assertEqual(claim["issued"], commit["issue"] - 3 * trace["cycles"])
        self.assertEqual(claim["iteration"], -3)
        self.assertEqual([c["iteration"] for c in wait["group_wait"]["deferred"]], [-2, -1, 0])

    def test_dynamic_and_mixed_claims(self):
        for name, field, threshold in (("LDGDEPBAR", "wr_sb", None), ("LDGSTS", "rd_sb", 2),
                                       ("LDG", "wr_sb", 1)):
            trace = [(1, set(), [(0, "LDGDEPBAR", "wr_sb")]), (1, set(), [(0, name, field)]),
                     (4, set(), [])]
            with self.assertRaises(UnsupportedStream):
                ordered_groups(trace, {2: (0, threshold)}, True)

    def test_random_repeated_traces(self):
        for seed in range(300):
            rng = Random(seed)
            table = {"LDGDEPBAR": rng.randrange(180), "LDG": rng.randrange(140), "S2R": rng.randrange(40)}
            trace, partial = [], {}
            for index in range(rng.randint(2, 21)):
                waits = {b for b in range(4) if rng.randrange(7) == 0}
                if rng.randrange(3) == 0 or index < 2:
                    sb = index if index < 2 else rng.randrange(2)
                    waits.discard(sb)
                    partial[index] = sb, rng.randint(1, 7)
                names = ("LDGDEPBAR", "LDGDEPBAR", "LDG", "S2R")
                claims = [(sb, names[sb], "wr_sb") for sb in rng.choices(range(4), k=rng.randrange(2))]
                trace.append((rng.randint(1, 7), waits, claims))
            loop = bool(seed % 3)
            expected = simulate(trace, partial, table, loop)
            groups = ordered_groups(trace, partial, loop)
            self.assertEqual(_estimate(trace, table, loop, groups)["cycles"], float(expected))
            rows = list(_issues(trace, table, loop, groups))
            self.assertEqual(rows[-1][1] + trace[-1][0], expected)
            for i, (_, _, claims) in enumerate(rows):
                for due, (sb, index, iteration, start, duration, _) in claims:
                    self.assertEqual(start, rows[index][1] + iteration * expected)
                    self.assertEqual(start + duration, due)
                    self.assertTrue(any(c[0] == sb for c in trace[index][2]))
                    self.assertTrue(sb in trace[i][1] or partial.get(i, (-1,))[0] == sb)


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class Staged(unittest.TestCase):
    def test_staged_mma_trace_and_rank(self):
        ir = (ROOT / "llvm-sass/examples/staged_mma.ll").read_text()
        anchor = "  call void @llvm.nvvm.cp.async.cg"
        dirty = ir.replace(anchor, "  store volatile i32 %t, ptr addrspace(3) %sa, align 4\n" + anchor)
        gpu = os.environ.get("SASSLLVM_GPU") == "1"
        case = {"block": [32], "grid": [7],
                "args": [{"buffer": name} for name in ("out", "a", "b")],
                "buffers": {"out": {"size": 512 * 7}, "a": {"hex": "803f" * 256 * 7, "readonly": True},
                            "b": {"hex": "803f" * 128 * 7, "readonly": True}},
                "expected": {"out": struct.pack("<f", 16).hex() * 128 * 7}}
        for text in (ir, dirty):
            for mode in ("default", "tuned"):
                s = Session(select_ir(text), schedule_mode=mode, order_strategy="default",
                            allow_execution="gpu" if gpu else None)
                self.assertEqual(s.compiled.sass.count("@!PT LDS RZ"), 3 if text == dirty else 0)
                opts = dict(scenario="cold", scenarios={"cold": {"LDGDEPBAR": 80, "*": 12}})
                orders = s.dispatch(dict(op="orders", objective="cycles", **opts))
                self.assertTrue(orders["ok"], orders.get("error"))
                winner = orders["candidates"][0]
                trace = s.dispatch(dict(op="trace", edits=winner["edits"], **opts))
                self.assertEqual(trace["candidate"]["cycles"], orders["candidate_cycles"][0])
                first, second = [r for r in trace["rows"] if r["opcode"] == "LDGDEPBAR"]
                partial, full = [r for r in trace["rows"] if r["opcode"] == "DEPBAR.LE"]
                self.assertTrue(any(c["pc"] == first["pc"] for c in partial["claims"]))
                self.assertEqual(partial["group_wait"]["deferred"][0]["pc"], second["pc"])
                self.assertTrue(any(c["pc"] == second["pc"] for c in full["claims"]))
                if gpu:
                    result = s.dispatch(dict(op="validate", base=s.revision, cases=[case],
                                             edits=[dict(op="order", strategy="pressure")]))
                    self.assertTrue(result["ok"], result.get("error"))


if __name__ == "__main__":
    unittest.main()
