"""Replay selected-instruction patches from LLVM and execute on sm_120."""
import os
from pathlib import Path
from random import Random
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule
from sassllvm import compile_ir, select_ir
from sassllvm.editor import Session
from sassllvm.ordering import order


EXAMPLES = Path(__file__).resolve().parents[2] / "llvm-sass/examples"


def start(name, **options):
    return Session(order(select_ir((EXAMPLES / f"{name}.ll").read_bytes())), **options)


def bind(inst, role, index, base):
    return {"op": "bind_operand", "id": inst.id, "role": role, "index": index, "base": base}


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
    def test_copy_pinned_inputs_with_required_reuse_and_replay(self):
        k = order(select_ir((EXAMPLES / "vadd.ll").read_bytes()))
        by_name = {i.origin: i for i in k.instructions}
        first = next(i for i in k.instructions if i.effect == "load")
        wide = [i for i in k.instructions if i.text.startswith("IMAD.WIDE")]
        assignments = ((first, 0, 20, 24), (first, 1, 2, 8),
                       (by_name["FADD"], 0, 8, 11), (by_name["BRA_P"], 0, 1, 4))
        pins = {i.uses[index]: src for i, index, src, dst in assignments}
        edits = [dict(bind(i, "use", index, dst), copy_pinned=True)
                 for i, index, src, dst in assignments]
        edits.extend({"op": "require_reuse", "id": i.id, "slots": ["Ra"]} for i in wide[:2])
        x = struct.pack("<64f", *range(64))
        y = struct.pack("<64f", *(2 * i for i in range(64)))
        expected = struct.pack("<57f", *(3 * i for i in range(57))) + b"\xa5" * 28
        for mode in ("default", "tuned"):
            s = Session(k, schedule_mode=mode, pins=pins)
            updated = self.patched(s, edits)
            self.assertEqual(len(updated["operand_bindings"]), 4)
            replay = Session(k, schedule_mode=mode, pins=pins)
            result = replay.dispatch(s.dispatch({"op": "patch"})["patch"])
            self.assertEqual(result["revision"], updated["revision"])
            self.assertEqual(replay.compiled.cubin, s.compiled.cubin)
            self.assertEqual(replay.pins, pins)
            rows = replay.dispatch({"op": "check", "ids": [i.id for i in wide[:2]]})["rows"]
            self.assertEqual([r["reuse_info"]["Ra"]["kind"] for r in rows], ["required"] * 2)
            self.assertEqual(run(replay, expected, 64, inputs=(x, y), scalars=(57,)), expected)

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
        wide = [i for i in s.kernel.instructions if i.text.startswith("IMAD.WIDE")]
        self.assertEqual(len(wide), 3)
        self.patched(s, [{"op": "require_reuse", "id": i.id, "slots": ["Ra"]} for i in wide[:2]])
        report = s.dispatch({"op": "check", "ids": [i.id for i in wide]})
        for row in report["rows"][:2]:
            self.assertEqual(row["reuse"], ["Ra"])
            self.assertEqual(row["reuse_info"]["Ra"]["kind"], "required")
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

    def test_fill_moves_address_and_load_together(self):
        k = select_ir((EXAMPLES / "vadd.ll").read_bytes())
        before = next(i.id for i in k.instructions if i.origin == "IMAD_WIDE")
        load_ids = {i.id for i in k.instructions if i.effect == "load"}
        xs = struct.pack("<64f", *range(64))
        ys = struct.pack("<64f", *(-2 * i for i in range(64)))
        expected = struct.pack("<57f", *(-i for i in range(57))) + b"\xa5" * 28
        for mode in ("default", "tuned"):
            s = Session(k, schedule_mode=mode)
            result = s.dispatch({"op": "fill", "before": before, "depth": 2, "ids": []})
            trial = next(t for t in result["candidates"] if len(t["edits"]) == 2
                         and t["edits"][-1]["id"] in load_ids)
            self.assertTrue(trial["ok"], trial.get("error"))
            self.assertEqual(self.patched(s, trial["edits"])["revision"], trial["revision"])
            self.assertEqual(run(s, expected, 64, inputs=(xs, ys), scalars=(57,)), expected)
            s = Session(k, schedule_mode=mode)
            target = next(i.id for i in reversed(k.instructions) if i.effect == "load")
            result = s.dispatch({"op": "hoist", "id": target, "depth": 2, "ids": [],
                                 "objective": "cycles", "scenario": "warm", "path": 1,
                                 "scenarios": {"warm": {"*": 12, "LDG": 80}}})
            trial = next(t for t in result["candidates"] if len(t["edits"]) == 2)
            self.assertEqual(trial["edits"][-1]["id"], target)
            self.assertEqual(self.patched(s, trial["edits"])["revision"], trial["revision"])
            self.assertEqual(run(s, expected, 64, inputs=(xs, ys), scalars=(57,)), expected)

    def test_local_operands_and_uniform_descriptors(self):
        x = struct.pack("<192f", *(i + 8 for i in range(192)))
        y = struct.pack("<192f", *(1 - 2 * i for i in range(192)))
        expected = struct.pack("<157f", *(9 - i for i in range(157))) + b"\xa5" * (35 * 4)
        for mode in ("default", "tuned"):
            s = start("vadd", schedule_mode=mode)
            by_name = {i.origin: i for i in s.kernel.instructions}
            first, second = [i for i in s.kernel.instructions if i.effect == "load"]
            store, add = by_name["STG"], by_name["FADD"]
            edits = [bind(by_name["default global descriptor"], "def", 0, 2),
                     bind(by_name["ISETP"], "def", 0, 1), bind(by_name["BRA_P"], "use", 0, 4),
                     bind(first, "use", 1, 4), bind(second, "use", 1, 6), bind(store, "use", 2, 8),
                     bind(first, "use", 0, 20), bind(second, "use", 0, 22),
                     bind(first, "def", 0, 8), bind(second, "def", 0, 9),
                     bind(add, "use", 0, 9), bind(add, "use", 1, 8), bind(add, "def", 0, 10),
                     bind(store, "use", 0, 11)]
            self.patched(s, edits)
            self.assertIn("@!P4 BRA", s.compiled.sass)
            self.assertIn("UMOV.64", s.compiled.sass)
            self.assertIn("FADD R10, R9, R8", s.compiled.sass)
            self.assertEqual(run(s, expected, 64, grid=3, inputs=(x, y), scalars=(157,)), expected)
            replay = start("vadd", schedule_mode=mode)
            replayed = replay.dispatch(s.dispatch({"op": "patch"})["patch"])
            self.assertEqual(replayed["revision"], s.revision)
            self.assertEqual(replay.compiled.cubin, s.compiled.cubin)

    def test_noncommutative_copy_cycle(self):
        source = """
            declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
            define void @diff(ptr %out, ptr %xs, ptr %ys) {
              %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
              %i = zext i32 %t to i64
              %xp = getelementptr i32, ptr %xs, i64 %i
              %yp = getelementptr i32, ptr %ys, i64 %i
              %dst = getelementptr i32, ptr %out, i64 %i
              %x = load i32, ptr %xp, align 4
              %y = load i32, ptr %yp, align 4
              %d = sub i32 %x, %y
              %m = xor i32 %d, %x
              %r = sub i32 %m, %y
              store i32 %r, ptr %dst, align 4
              ret void
            }
        """
        rng = Random(0xa12)
        xs = [0, 0x7fffffff, 0xffffffff, 0x80000000] + [rng.getrandbits(32) for _ in range(124)]
        ys = [1, 1, 0xffffffff, 0x80000000] + [rng.getrandbits(32) for _ in range(124)]
        expected = struct.pack("<128I", *((((x - y) ^ x) - y) & 0xffffffff for x, y in zip(xs, ys)))
        inputs = struct.pack("<128I", *xs), struct.pack("<128I", *ys)
        k = select_ir(source)
        sub = next(i for i in k.instructions if i.origin == "ISUB")
        loads = {i.defs[0]: i for i in k.instructions if i.effect == "load"}
        left, right = [loads[v] for v in sub.uses]
        for mode in ("default", "tuned"):
            s = Session(k, order_strategy="default", schedule_mode=mode)
            # Both original values are live through the subtract. Force
            # crossed inputs and let the result clobber the first input.
            self.patched(s, [bind(left, "def", 0, 8), bind(right, "def", 0, 9),
                             bind(sub, "use", 0, 9), bind(sub, "use", 1, 8),
                             bind(sub, "def", 0, 9)])
            self.assertIn("IADD R9, PT, R9, -R8", s.compiled.sass)
            self.assertEqual(run(s, expected, 128, inputs=inputs), expected)
            self.patched(s, [{"op": "select", "id": sub.id, "choice": 1},
                             {"op": "order", "strategy": "pressure"}])
            self.assertIn("IADD3 R9, R9, -R8, RZ", s.compiled.sass)
            self.assertEqual(run(s, expected, 128, inputs=inputs), expected)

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

    def test_fixed_output_to_next_inline_input(self):
        source = """
            define void @two_asm(ptr %out, i32 %x) {
              %a = call i32 asm sideeffect "IADD $0, PT, $1, 0x1;", "={R12},{R15}" (i32 %x)
              %b = call i32 asm sideeffect "IADD $0, PT, $1, 0x2;", "={R20},{R12}" (i32 %x)
              %s = add i32 %a, %b
              store i32 %s, ptr %out, align 4
              ret void
            }
        """
        for code in [source, source.replace("={R20},{R12}", "={R12},0")]:
            s = Session(order(select_ir(code)))
            detail = s.dispatch({"op": "inspect"})
            edge = next(e for e in detail["blocks"][0]["fixed_dependencies"]
                        if e["value"] == "R12" and e["kind"] == "WAR")
            candidates = s.dispatch({"op": "fill", "before": edge["before"]})["candidates"]
            self.assertFalse(any(c["edits"][0]["id"] == edge["after"] for c in candidates))
            invalid = [{"op": "move", "id": edge["after"], "before": edge["before"]}]
            failed = s.dispatch({"op": "apply", "base": s.revision, "edits": invalid})
            self.assertEqual(failed["kind"], "live_conflict")
            self.assertEqual(s.revision, detail["revision"])
            self.patched(s, [{"op": "order"}])
            for x in (0, 19, 0x7fffffff, 0xffffffff):
                expected = struct.pack("<I", (2 * x + 3) & 0xffffffff)
                self.assertEqual(run(s, expected, 1, scalars=(x,)), expected)

    def test_tensor_padding_diff(self):
        # BF16 packed 1.0 and 2.0 yield a dot product of 32 at every lane.
        a = struct.pack("<I", 0x3f803f80) * (32 * 4)
        b = struct.pack("<I", 0x40004000) * (32 * 2)
        c = struct.pack("<128f", *range(128))
        expected = struct.pack("<128f", *range(32, 160))
        for mode in ("default", "tuned"):
            s = start("tensor", schedule_mode=mode)
            mma = next(i for i in s.kernel.instructions if i.text.startswith("HMMA"))
            store = next(i for i in s.kernel.instructions if i.effect == "store")
            generated, = s.dispatch({"op": "inspect"})["padding"]
            page = s.dispatch({"op": "check", "around": generated["id"], "limit": 3})
            first, pad, last = page["rows"]
            self.assertEqual(first["id"], mma.id)
            self.assertEqual(pad["origin"], generated["origin"])
            self.assertEqual(pad["flags"], 0)
            self.assertEqual(last["issue"] - first["issue"], 28)
            self.assertEqual(run(s, expected, 32, inputs=(a, b, c)), expected)

            edits = [{"op": "insert", "before": store.id, "id": "slot", "sass": "NOP"},
                     {"op": "pin", "reg": mma.defs[0], "base": 16}]
            changes = self.patched(s, edits)["changes"]["rows"]
            removed = next(row for row in changes if row["id"] == generated["id"])
            self.assertIsNone(removed["after"])
            self.assertFalse(s.compiled.padding)
            self.assertEqual(run(s, expected, 32, inputs=(a, b, c)), expected)
            self.patched(s, [{"op": "restore", "id": "slot"}])
            self.assertTrue(s.compiled.padding)
            self.assertEqual(run(s, expected, 32, inputs=(a, b, c)), expected)

            self.patched(s, [{"op": "unpin", "reg": mma.defs[0]},
                             bind(mma, "use", 0, 8), bind(mma, "use", 1, 4),
                             bind(mma, "use", 2, 12), bind(mma, "def", 0, 16),
                             bind(store, "use", 0, 20)])
            self.assertIn("HMMA.16816.F32.BF16 {R16,R17,R18,R19}, {R8,R9,R10,R11}",
                          s.compiled.sass)
            self.assertIn("MOV R20, R16", s.compiled.sass)
            self.assertEqual(run(s, expected, 32, inputs=(a, b, c)), expected)

    def test_initial_ordering_retries(self):
        x = struct.pack("<256f", *(3 * i + 7 for i in range(256)))
        y = struct.pack("<256f", *(-2 * i for i in range(256)))
        expected = struct.pack("<225f", *(i + 7 for i in range(225))) + b"\xa5" * (31 * 4)
        xs = struct.pack("<256I", *range(256))
        reversed_tiles = struct.pack("<256I", *((i & 128) + 2 * ((i & 127) ^ 127) for i in range(256)))
        for name, budget, ref, launch in [
                ("vadd", 7, expected, dict(block=64, grid=4, inputs=(x, y), scalars=(225,))),
                ("shared", 4, reversed_tiles, dict(block=128, grid=2, inputs=(xs,)))]:
            source = (EXAMPLES / f"{name}.ll").read_bytes()
            selected = select_ir(source)
            for mode in ("default", "tuned"):
                if name == "vadd":
                    open_budget = Session(selected, order_strategy="default", schedule_mode=mode)
                    entry = selected.blocks[0].id
                    rest = open_budget.kernel.blocks[1:]
                    request = {"op": "orders", "block": entry, "objective": "pressure",
                               "focus": selected.blocks[0].instructions[-1].id, "compact": True, "ids": []}
                    best = open_budget.dispatch(request)["candidates"][0]
                    self.assertLess(best["delta"]["allocation"]["pressure"]["R"], 0)
                    self.assertEqual(self.patched(open_budget, best["edits"])["revision"], best["revision"])
                    self.assertEqual(open_budget.kernel.blocks[1:], rest)
                    self.assertEqual(run(open_budget, ref, **launch), ref)
                options = dict(max_regs=budget, schedule_mode=mode, pressure_retry=True,
                               spill=True, rematerialize=True)
                s = Session(selected, order_strategy="default", **options)
                direct = compile_ir(source, **options)
                self.assertEqual(direct.cubin, s.compiled.cubin)
                self.assertEqual(direct.ordering["selected"], "pressure")
                self.assertFalse(direct.allocation.spills or direct.allocation.rematerialized)
                self.assertLessEqual(direct.allocation.usage["R"], budget)
                self.assertEqual(run(s, ref, **launch), ref)
                for strategy in ("reuse", "pressure"):
                    self.patched(s, [{"op": "order", "strategy": strategy}])
                    self.assertEqual(run(s, ref, **launch), ref)

    def test_verified_sequences(self):
        source = """
            declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
            define void @sum32(ptr %out, ptr %xs, ptr %ys) {
              %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
              %i = zext i32 %t to i64
              %xp = getelementptr i32, ptr %xs, i64 %i
              %yp = getelementptr i32, ptr %ys, i64 %i
              %dst = getelementptr i32, ptr %out, i64 %i
              %x = load i32, ptr %xp, align 4
              %y = load i32, ptr %yp, align 4
              %r = add i32 %x, %y
              store i32 %r, ptr %dst, align 4
              ret void
            }
        """
        rng = Random(513)
        xs = [0, 0x7fffffff, 0xffffffff, 0x80000000] + [rng.getrandbits(32) for _ in range(252)]
        ys = [1, 1, 0xffffffff, 0x80000000] + [rng.getrandbits(32) for _ in range(252)]
        expected = struct.pack("<256I", *((x + y) & 0xffffffff for x, y in zip(xs, ys)))
        inputs = struct.pack("<256I", *xs), struct.pack("<256I", *ys)
        kernel = order(select_ir(source))
        add = next(i for i in kernel.instructions if i.origin == "IADD")
        for schedule in ("default", "tuned"):
            s = Session(kernel, schedule_mode=schedule)
            self.patched(s, [{"op": "insert", "before": add.id, "id": "probe",
                              "uses": list(add.uses), "temps": 1, "sass": "IMAD $t0,$0,$1,RZ; NOP"}])
            for body in ("MOV $t0,$1; IMAD $0,$t0,1,$2",
                         "MOV32I $t0,0xffffffff; IADD3 $0,$1,$2,$t0; IADD $0,PT,$0,1",
                         "IADD $t0,PT,$1,0xffffffff; IADD3 $0,$t0,1,$2",
                         "IMAD $t0,$1,RZ,0x80000000; IADD3 $0,$1,$2,$t0; IADD $0,PT,$0,-2147483648",
                         "IMAD $0,$1,$2,RZ; IMAD $t0,$2,$1,RZ; "
                         "IADD $0,PT,$0,-$t0; IADD3 $0,$0,$1,$2"):
                self.patched(s, [{"op": "rewrite", "id": add.id, "temps": 1, "sass": body}])
                self.assertEqual(run(s, expected, 256, inputs=inputs), expected)
                self.patched(s, [{"op": "restore", "id": add.id}])


if __name__ == "__main__":
    unittest.main()
