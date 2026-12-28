"""Edit a multi-output inline SASS statement under pressure, then run it."""

from itertools import product
import os
from random import Random
import unittest

from sassllvm import compile_ir, select_ir
from sassllvm.allocation import RegisterPressureError
from sassllvm.allocation_banks import evaluate_banks
from sassllvm.editor import Session
from test_codegen_gpu import GPU, TID, launch, pack
from test_editor_bindings import bind, unbind
from test_scalarize import mask_reduction


SLOTS = ("Ra", "Rb", "Rc")


def kernel(slot):
    # Both IADD3s read the same thread index. Keep four unrelated computed
    # values and four more arguments live across the early-clobber outputs.
    def add(dst, a, b):
        inputs = [a, b]
        inputs.insert(SLOTS.index(slot), "$2")
        return f"IADD3 {dst}, " + ", ".join(inputs) + ";"

    body = add("$0", "$3", "$4") + " " + add("$1", "$5", "$6")
    args = ", ".join(f"i32 %k{i}" for i in range(8))
    before = "\n".join(f"%x{i} = xor i32 %t, %k{i}" for i in range(4))
    terms = [f"%x{i}" for i in range(4)] + [f"%k{i}" for i in range(4, 8)]
    after = "\n".join(f"%y{i+1} = add i32 %y{i}, {v}" for i, v in enumerate(terms))
    return select_ir(f"""
        {TID}
        define void @inline_pressure(ptr %dst, i32 %a, i32 %b, i32 %c, i32 %d, {args}) {{
          %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
          {before}
          %pair = call {{i32, i32}} asm sideeffect "{body}", "=&r,=&r,r,r,r,r,r"
              (i32 %t, i32 %a, i32 %b, i32 %c, i32 %d)
          %left = extractvalue {{i32, i32}} %pair, 0
          %right = extractvalue {{i32, i32}} %pair, 1
          %y0 = xor i32 %left, %right
          {after}
          %out = getelementptr i32, ptr %dst, i32 %t
          store i32 %y8, ptr %out, align 4
          ret void
        }}
    """)


def apply(session, edits):
    return session.dispatch(dict(op="apply", base=session.revision, edits=edits, ids=[]))


class InlinePressure(unittest.TestCase):
    def constrain(self, session, site, slot, regs, delay, *, rebind=False):
        keys = [("def", i) for i in range(2)] + [("use", i) for i in range(5)]
        edits = [unbind(site, *key) for key in keys] if rebind else [
            dict(op="require_reuse", id=site, part=0, slots=[slot])]
        edits.extend(bind(site, *key, n) for key, n in zip(keys, regs, strict=True))
        edits.append(dict(op="min_stall", id=site, cycles=delay))
        result = apply(session, edits)
        self.assertTrue(result["ok"], result.get("error"))
        image = session.compiled
        pcs = [i for i, name in enumerate(image.ids) if name == site]
        self.assertEqual(len(pcs), 2)
        self.assertEqual(pcs[1], pcs[0] + 1)
        for part, pc in enumerate(pcs):
            op = image.machine.instructions[pc]
            self.assertEqual(op.mnemonic, "IADD3")
            self.assertEqual(op.slots["Rd"], regs[part])
            expected = list(regs[3 + 2 * part:5 + 2 * part])
            expected.insert(SLOTS.index(slot), regs[2])
            self.assertEqual([op.slots[k] for k in SLOTS], expected)
        first = image.machine.instructions[pcs[0]]
        self.assertGreaterEqual(first.controls["stall"], delay)
        self.assertEqual(first.controls["yield_val"], 0)
        self.assertIn(slot, first.reuse_slots)
        self.assertIn(regs[2], evaluate_banks(image.machine).instructions[pcs[1]].reused)

    def test_only_seven_words_and_two_outputs(self):
        for slot in SLOTS:
            k = kernel(slot)
            site, = [op for op in k.instructions if op.effect == "inline"]
            self.assertTrue(site.early)
            with self.assertRaisesRegex(RegisterPressureError, "requires 7 simultaneous R words"):
                Session(k, max_regs=6, order_strategy="source", rematerialize=True, spill=True)
            session = Session(k, max_regs=8, reserved={"R": (7,)}, order_strategy="source",
                              rematerialize=True, spill=True, reuse=False)
            regs = [6, 3, 1, 2, 4, 5, 0]
            self.constrain(session, site.id, slot, regs, 3)
            a = session.compiled.allocation
            self.assertTrue(a.rematerialized)
            self.assertTrue(a.spills)
            self.assertLessEqual(a.usage["R"], 7)
            rev, cubin = session.revision, session.compiled.cubin
            # The marked operand must survive the issue group. A stall
            # requiring END_GROUP would invalidate that guarantee.
            rejected = apply(session, [dict(op="min_stall", id=site.id, cycles=13)])
            self.assertEqual((rejected["kind"], rejected["code"]), ("controls", "end-group"))
            aliases = [unbind(site.id, "use", 0), bind(site.id, "use", 0, regs[0])]
            self.assertFalse(apply(session, aliases)["ok"])
            self.assertEqual(session.revision, rev)
            self.assertEqual(session.compiled.cubin, cubin)
            self.constrain(session, site.id, slot, regs[::-1], 11, rebind=True)

    def test_predicate_reduction_needs_three_simultaneous_inputs(self):
        # Even when every intermediate can be spilled, the final physical
        # PLOP3 must be able to read its three distinct predicates at once.
        source = mask_reduction(8, "xor")
        opts = dict(order_strategy="pressure", max_regs=8, spill=True, rematerialize=True)
        image = compile_ir(source, reserved={"P": (3, 4, 5, 6)}, **opts)
        self.assertEqual(image.allocation.usage["P"], 3)
        with self.assertRaisesRegex(RegisterPressureError, "requires 3 simultaneous P words") as exc:
            compile_ir(source, reserved={"P": (2, 3, 4, 5, 6)}, **opts)
        self.assertEqual(exc.exception.file, "P")

    @GPU
    @unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "long allocation matrix")
    def test_bound_outputs_and_reuse(self):
        rng = Random(82305)
        for slot in SLOTS:
            k = kernel(slot)
            site, = [op.id for op in k.instructions if op.effect == "inline"]
            for n, mode, remat in product((7, 10, 16), ("default", "tuned"), (False, True)):
                with self.subTest(slot=slot, n=n, mode=mode, remat=remat):
                    session = Session(k, max_regs=n, order_strategy="pressure",
                                      rematerialize=remat, spill=True, schedule_mode=mode,
                                      reuse=n != 10, bank_aware=n != 16)
                    self.constrain(session, site, slot, rng.sample(range(n), 7), rng.choice((3, 7, 11)))
                    for _ in range(2):
                        a, b, c, d, *ks = [rng.getrandbits(32) for _ in range(12)]
                        gold = [(((i + a + b) ^ (i + c + d)) + sum(i ^ k for k in ks[:4])
                                 + sum(ks[4:])) & 0xffffffff for i in range(128)]
                        out, = launch(session.compiled, [bytes(512), a, b, c, d, *ks], block=128)
                        self.assertEqual(out, pack("I", gold))
