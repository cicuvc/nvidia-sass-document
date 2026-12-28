"""Extra waits and minimum delays on top of fully scheduled physical code."""
import json
import os
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_controls import ControlError, _verify_bits, retime
from sassllvm.model import Block, Inst, Kernel
from test_editor import add_kernel, apply, ffma_kernel
from test_editor_gpu import run
from test_editor_orders import guarded_load
from test_editor_writeback import dense


def code(text):
    return Session(Kernel("ctrl", (), {}, (Block("entry", (
        Inst("site", text, effect="inline"), Inst("exit", "EXIT", effect="branch"),
    )),)))


def floor(site, cycles, part=0):
    return dict(op="min_stall", id=site, cycles=cycles, part=part)


def wait(part, **kwargs):
    return dict(op="wait_for", id="site", part=part, producer="site", **kwargs)


def replay(session, fresh):
    request = session.dispatch({"op": "patch", "checked": True})["patch"]
    result = fresh.dispatch(json.loads(json.dumps(request)))
    if not result["ok"] or fresh.revision != session.revision or fresh.compiled.cubin != session.compiled.cubin:
        raise AssertionError(result)
    return result


class Controls(unittest.TestCase):
    def rejected(self, s, error, *edits):
        original = s.revision, s.compiled.cubin, s.dispatch({"op": "patch"})
        result = apply(s, *edits)
        self.assertFalse(result["ok"], result)
        self.assertEqual((result["kind"], result["code"]), ("controls", error), result)
        self.assertEqual((s.revision, s.compiled.cubin, s.dispatch({"op": "patch"})), original)

    def test_floors_follow_ids_and_replay(self):
        s = Session(add_kernel())
        rev, image = s.revision, s.compiled.cubin
        a, b = floor("a", 5), floor("b", 15)
        trial, rejected = s.dispatch(dict(op="preview", candidates=[[a, b], [floor("a", 12)]]))["candidates"]
        self.assertTrue(trial["ok"], trial.get("error"))
        self.assertEqual(rejected["code"], "end-group")
        self.assertEqual((s.revision, s.compiled.cubin), (rev, image))
        result = s.dispatch(dict(op="apply", base=rev, edits=[a, b], expected_revision=trial["revision"]))
        self.assertEqual(result, trial)
        self.assertEqual(result["control_overrides"], [dict(a, pc=0, stall=5), dict(b, pc=1, stall=15)])
        self.assertEqual(result["delta"]["static_stall_sum"], 13)
        self.assertEqual(result["changes"]["bindings"], {})
        self.assertNotEqual(s.compiled.cubin, image)
        for op in ("check", "inspect"):
            self.assertEqual(s.dispatch(dict(op=op))["control_overrides"], result["control_overrides"])
        compact, = s.dispatch(dict(op="preview", candidates=[[]], compact=True))["candidates"]
        self.assertEqual(compact["control_override_count"], 2)
        self.assertNotIn("control_overrides", compact)
        moved = apply(s, dict(op="move", id="out", before="a"))
        self.assertEqual([r["pc"] for r in moved["control_overrides"]], [1, 2])
        self.assertEqual(replay(s, Session(add_kernel()))["control_overrides"], moved["control_overrides"])
        back = apply(s, dict(op="move", id="out", after="add"), dict(op="release_stall", id="a"),
                     dict(op="release_stall", id="b"))
        self.assertEqual(back["control_overrides"], [])
        self.assertEqual((s.revision, s.compiled.cubin), (rev, image))
        # Already satisfied constraints remain explicit across recompiles.
        result = apply(s, floor("b", 1))
        self.assertEqual(result["control_overrides"][0]["stall"], 6)
        self.assertEqual(s.compiled.cubin, image)
        self.assertNotEqual(s.revision, rev)

    def test_floor_types_limits_and_rollback(self):
        s = Session(add_kernel())
        for cycles in (-1, 0, 16, True, 1.0, "3", None, []):
            self.rejected(s, "cycles", floor("a", cycles))
        for part in (False, -1, [], "0", 1.0):
            self.rejected(s, "site", floor("a", 2, part))
        self.rejected(s, "missing-site", floor("a", 2, 1))
        self.rejected(s, "missing", dict(op="release_stall", id="a"))
        self.rejected(s, "conditional", floor("ret", 2))
        self.rejected(s, "end-group", floor("b", 10), floor("a", 12))
        for edit in (dict(floor("a", 2), yield_val=1), dict(op="min_stall", id="a"),
                     dict(op="wait_for", id="a", producer="b", sb=0)):
            self.assertEqual(apply(s, edit)["kind"], "invalid_edit")

    def test_control_only_trials_reuse_fresh_automatic_image(self):
        s, expected = Session(add_kernel()), Session(add_kernel())
        self.assertTrue(apply(s, floor("a", 9))["ok"])
        # A non-control edit must rebuild the automatic schedule even
        # when the current constraint survives the new allocation.
        bind = dict(op="bind_operand", id="add", role="use", index=0, base=12)
        self.assertTrue(apply(s, bind)["ok"])
        bindings = apply(expected, bind)["operand_bindings"]
        short, long = floor("a", 3), floor("a", 8)
        with (patch("sassllvm.editor.compile_kernel", side_effect=AssertionError("unexpected allocation")),
              patch("sassllvm.editor.retime", wraps=retime) as rebuild):
            trial, other = s.dispatch(dict(op="preview", candidates=[[short], [long, short]]))["candidates"]
            self.assertEqual(trial["revision"], other["revision"])
            self.assertEqual(apply(s, short)["control_overrides"][0]["stall"], 3)
            self.assertEqual(rebuild.call_count, 1)
            result = apply(s, dict(op="release_stall", id="a"))
            self.assertEqual(result["operand_bindings"], bindings)
            self.assertEqual(s.compiled.cubin, expected.compiled.cubin)
            self.assertEqual(s.revision, expected.revision)
        replay(s, Session(add_kernel()))

    def test_gap_on_latest_coclaim_and_trace(self):
        s = code("LDG.E R8,[{R2,R3}]; LDG.E R9,[{R4,R5}]; MOV32I R20,5; IADD R10,PT,R8,R9")
        rev, image = s.revision, s.compiled.cubin
        trial = s.dispatch(dict(op="trace", scenario="cold", scenarios={"cold": {"LDG": 100}},
                                edits=[wait(2)]))
        self.assertEqual(trial["candidate"]["rows"][2]["wait_cycles"], 98)
        self.assertEqual((s.revision, s.compiled.cubin), (rev, image))
        result = apply(s, wait(2))
        event, = result["control_overrides"]
        self.assertEqual(event["gap_fix"], {"id": "site", "part": 1, "pc": 1, "stall": 2})
        self.assertTrue(event["added"])
        rows = s.dispatch({"op": "check"})["rows"]
        self.assertEqual([c["pc"] for c in rows[2]["waits"][0]["claims"]], [0, 1])
        self.assertEqual(rows[3]["waits"][0]["claims"], [])
        self.assertEqual(rows[3]["controls"]["req_bits"], [event["sb"]])
        self.rejected(s, "retired", wait(3))
        self.rejected(s, "retired", wait(3, producer_part=1))
        release = dict(wait(2), op="release_wait")
        self.assertEqual(apply(s, release)["revision"], rev)
        self.assertEqual(s.compiled.cubin, image)
        self.rejected(s, "missing", release)
        self.rejected(s, "retired", wait(3), wait(2))
        satisfied = apply(s, wait(3))
        self.assertFalse(satisfied["control_overrides"][0]["added"])
        self.assertEqual(s.compiled.cubin, image)
        self.assertNotEqual(s.revision, rev)

    def test_read_release_and_both_claims(self):
        s = code("LDG.E R8,[{R2,R3}]; MOV32I R20,5; MOV R2,R1; MOV R9,R8")
        rd, wr = wait(1, field="rd_sb"), wait(1)
        result = apply(s, wr, rd)
        events = result["control_overrides"]
        self.assertEqual({e["field"] for e in events}, {"wr_sb", "rd_sb"})
        self.assertEqual(sum("gap_fix" in e for e in events), 1)
        rows = s.dispatch({"op": "check"})["rows"]
        claims = rows[0]["controls"]
        self.assertEqual(set(rows[1]["controls"]["req_bits"]), {claims["wr_sb"], claims["rd_sb"]})
        remaining, = apply(s, dict(wr, op="release_wait"))["control_overrides"]
        self.assertEqual(remaining["field"], "rd_sb")
        self.assertEqual(remaining["sb"], claims["rd_sb"])
        self.assertEqual(remaining["gap_fix"]["stall"], 2)

    def test_invalid_waits(self):
        s = code("LDG.E R8,[{R2,R3}]; MOV32I R20,5; MOV R9,R8")
        self.rejected(s, "no-claim", wait(1, field="rd_sb"))
        self.rejected(s, "no-claim", wait(2, producer_part=1))
        self.rejected(s, "order", wait(1, producer_part=2))
        self.rejected(s, "order", wait(1, producer_part=1))
        self.rejected(s, "field", wait(1, field=[]))
        self.rejected(s, "missing-site", wait(1, producer_part=3))
        self.rejected(s, "site", wait(1, producer_part=True))
        s = Session(guarded_load())
        self.rejected(s, "order", dict(op="wait_for", producer="ld", id="ret"))
        # LDC requires first-access waits. It can share an SB with an
        # ordinary LDG on either side of the producer being edited.
        for first, second, part in (("LDC R8,c[0][0x28]", "LDG.E R9,[{R4,R5}]", 1),
                                    ("LDG.E R8,[{R2,R3}]", "LDC R9,c[0][0x28]", 0)):
            s = code(f"{first}; {second}; MOV32I R20,5; IADD R10,PT,R8,R9")
            self.rejected(s, "first-access", wait(2, producer_part=part))
            self.rejected(s, "first-access", wait(2, producer_part=1 - part))

    def test_uneditable_sites_and_protocol_boundaries(self):
        for op, error in (("ERRBAR", "fixed"), ("BAR.SYNC 0x0", "protocol"),
                          ("WARPSYNC.ALL", "protocol"), ("LDGDEPBAR", "protocol"),
                          ("@P0 MOV32I R20,5", "conditional")):
            s = code(f"LDG.E R8,[{{R2,R3}}]; {op}; MOV32I R21,6; MOV R9,R8")
            self.rejected(s, error, floor("site", 2, 1))
            self.rejected(s, error, wait(2))

    def test_inserted_sites_cannot_disappear_silently(self):
        s = Session(add_kernel())
        old = s.revision
        insert = dict(op="insert", id="probe", before="add", sass="NOP; NOP")
        restore = dict(op="restore", id="probe")
        result = apply(s, insert, floor("probe", 4, part=1))
        self.assertTrue(result["ok"], result.get("error"))
        replay(s, Session(add_kernel()))
        self.rejected(s, "missing-site", restore)
        remove = dict(op="release_stall", id="probe", part=1)
        self.assertEqual(apply(s, restore, remove)["revision"], old)
        replay(s, Session(add_kernel()))

    def test_binding_reuse_and_writeback_survive_retiming(self):
        opts = dict(required_reuse={("x", 0): ("Ra", "Rc")}, reuse=False)
        s = Session(ffma_kernel(), **opts)
        earlier = s.dispatch({"op": "check"})["rows"][3]["reuse_info"]
        result = apply(s, floor("x", 5))
        self.assertTrue(result["ok"], result.get("error"))
        row = s.dispatch({"op": "check"})["rows"][3]
        self.assertEqual(row["reuse_info"], earlier)
        self.assertEqual(set(row["reuse"]), {"Ra", "Rc"})
        replay(s, Session(ffma_kernel(), **opts))
        self.rejected(s, "end-group", floor("x", 12))
        s = Session(dense(), pins={"loaded": 0}, writeback_aware=True, bank_aware=False)
        self.assertEqual(s.compiled.allocation.writeback.conflicts, 1)
        self.assertEqual(apply(s, floor("ldg", 3))["delta"]["writeback"]["conflicts"], -1)
        self.assertEqual(s.compiled.allocation.writeback.conflicts, 0)

    def test_encoding_integrity_and_failed_verification(self):
        s = Session(add_kernel())
        old = s.compiled.machine.encode()
        record = dict(floor("a", 3), pc=0, stall=3)
        for bit in (0, 70, 105, 109, 116, 122, 127):
            new = old.copy()
            lo, hi = new[0]
            word = ((hi << 64 | lo) & ~(15 << 105) | 3 << 105) ^ (1 << bit)
            new[0] = word & (2**64 - 1), word >> 64
            with self.assertRaises(ControlError):
                _verify_bits(old, new, [record])
        with patch("sassllvm.editor_controls._verify_bits", side_effect=ValueError("bad encoding")):
            self.rejected(s, "verification", floor("a", 3))
        self.assertTrue(apply(s, floor("a", 3))["ok"])


@unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kernel = select_ir((ROOT / "experiments/sm120_schedule/ticket_overlap.ll").read_bytes())

    def ticket(self, mode, mask):
        options = dict(order_strategy="default", schedule_mode=mode)
        s = Session(self.kernel, **options)
        atoms = [r for r in s.dispatch({"op": "check"})["rows"] if r["mnemonic"] == "ATOMG"][:4]
        self.assertEqual(len(atoms), 4)
        edits = [dict(op="wait_for", producer=a["id"], id=b["id"])
                 for bit, (a, b) in enumerate(zip(atoms, atoms[1:])) if mask & (1 << bit)]
        old = s.compiled.machine.encode()
        result = apply(s, *edits)
        self.assertTrue(result["ok"], result.get("error"))
        for pc, ((lo, hi), (lo2, hi2)) in enumerate(zip(old, s.compiled.machine.encode(), strict=True)):
            allowed = 0
            for bit, (a, b) in enumerate(zip(atoms, atoms[1:])):
                if mask & (1 << bit):
                    if a["pc"] == pc:
                        allowed |= 15 << 41
                    if b["pc"] == pc:
                        allowed |= 1 << (52 + a["controls"]["wr_sb"])
            self.assertEqual(lo, lo2)
            self.assertFalse((hi ^ hi2) & ~allowed)
        return s, options

    def test_ticket_checked_replay(self):
        for mode in ("default", "tuned"):
            s, options = self.ticket(mode, 7)
            result = replay(s, Session(self.kernel, **options))
            self.assertEqual(len(result["control_overrides"]), 3)

    def test_async_protocol_sites_rejected(self):
        src = (ROOT / "llvm-sass/examples/staged_mma.ll").read_bytes()
        s = Session(select_ir(src), order_strategy="default", schedule_mode="tuned")
        rows = s.dispatch({"op": "check"})["rows"]
        for name in ("LDGSTS", "LDGDEPBAR", "DEPBAR"):
            row = next(r for r in rows if r["mnemonic"] == name)
            result = apply(s, floor(row["id"], 3, row["part"]))
            self.assertEqual((result["kind"], result["code"]), ("controls", "protocol"))

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_5090_ticket_wait_combinations(self):
        masks = range(8) if os.environ.get("SASSLLVM_STRESS") == "1" else (2, 7)
        grid = 17
        for mode in ("default", "tuned"):
            for mask in masks:
                s, _ = self.ticket(mode, mask)
                for shift in range(6):
                    width = 1 << shift
                    total = (32 // width) * sum(range(4 * width))
                    expected = struct.pack("<I", total) * (128 * grid)
                    got = run(s, expected, 128, grid=grid, inputs=(bytes(len(expected)),), scalars=(shift,))
                    self.assertEqual(got, expected, (mode, mask, shift))


if __name__ == "__main__":
    unittest.main()
