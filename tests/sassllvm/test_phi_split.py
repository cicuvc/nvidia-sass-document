"""Joint PHI copy placement and coloring on scalar and aligned GPR loops."""
from dataclasses import replace
import json
import unittest

from sassllvm import compile_ir, compile_kernel, select_ir
from sassllvm.allocation import AllocationError
from sassllvm.editor import Session
from sassllvm.lower import _copy
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import order
from test_codegen_gpu import GPU, launch, pack
from test_compiler import run_cli

IR = """
define void @shift(ptr %out, i32 %n) {
entry:
  br label %loop
loop:
  %cur = phi i32 [29, %entry], [%next, %loop]
  %prev = phi i32 [7, %entry], [%cur, %loop]
  %i = phi i32 [0, %entry], [%inc, %loop]
  %sum = xor i32 %prev, 37
  %next = add i32 %cur, %sum
  %late = add i32 %cur, %cur
  %r = xor i32 %late, %next
  %p = getelementptr i32, ptr %out, i32 %i
  store i32 %r, ptr %p
  %inc = add i32 %i, 1
  %more = icmp ult i32 %inc, %n
  br i1 %more, label %loop, label %exit
exit:
  ret void
}
"""


def split_loop(before):
    loop = IR.replace(", %loop]", ", %latch]")
    return loop.replace(f"  %{before} = ", f"  br label %latch\nlatch:\n  %{before} = ")


def rotate(width=1, count=1):
    """Each lane computes (a, b) = (a + b + 7, a) and returns twice the old a."""
    regs = dict(out=Reg("R", 2), n=Reg(), p=Reg("P"), desc=Reg("UR", 2))
    entry, loop, back, stores = [], [], [], []
    for j in range(count):
        suffix = str(j) if j else ""
        names = ("a", "b", "cur.in", "prev.in", "cur", "prev", "sum", "next", "late")
        regs.update({v + suffix: Reg("R", width) for v in names})

        def copy(site, dst, src):
            return _copy(site + suffix, dst + suffix, src + suffix, regs)

        def lanes(dst, template, *uses):
            text = "; ".join(template.replace("?", str(i)).replace("!", str(i + 1 + 13*j))
                             for i in range(width))
            return Inst(dst + suffix, text, (dst + suffix,), tuple(v + suffix for v in uses))

        entry.extend([lanes("a", "MOV32I ${0:?}, !"), lanes("b", "MOV32I ${0:?}, 9"),
                      copy("seedcur", "cur.in", "a"), copy("seedprev", "prev.in", "b")])
        loop.extend([copy("old", "cur", "cur.in"), copy("past", "prev", "prev.in"),
                     lanes("sum", "IADD ${0:?}, PT, ${1:?}, 7", "prev"),
                     lanes("next", "IADD ${0:?}, PT, ${1:?}, ${2:?}", "cur", "sum"),
                     lanes("late", "IADD ${0:?}, PT, ${1:?}, ${2:?}", "cur", "cur")])
        back.extend([copy("storecur", "cur.in", "next"), copy("storeprev", "prev.in", "cur")])
        op = {1: "STG.E", 2: "STG.E.64", 4: "STG.E.128"}[width]
        stores.append(Inst("store" + suffix, f"{op} desc[$0][$1+{4*width*j}], $2",
                           uses=("desc", "out", "late" + suffix), effect="store"))
    entry.extend([Inst("out", "LDC.64 $0,#param(ptr)", ("out",)),
                  Inst("desc", "LDCU.64 $0,#spec_const(SLOT_DEFAULT_CDESC)", ("desc",)),
                  Inst("n", "LDC $0,#param(n)", ("n",))])
    loop.extend(back)
    loop.extend([Inst("dec", "IADD $0, PT, $1, -1", ("n",), ("n",)),
                 Inst("pred", "ISETP.NE.AND $0, PT, $1, RZ, PT", ("p",), ("n",)),
                 Inst("jump", "@$0 BRA #label(loop)", uses=("p",), effect="branch")])
    stores.append(Inst("end", "EXIT", effect="branch"))
    return Kernel("rotate", (("ptr", 8), ("n", 4)), regs, (
        Block("entry", tuple(entry), ("loop",)), Block("loop", tuple(loop), ("loop", "exit")),
        Block("exit", tuple(stores))))


def changed(kernel, site, **fields):
    return replace(kernel, blocks=tuple(replace(b, instructions=tuple(
        replace(i, **fields) if i.id == site else i for i in b.instructions)) for b in kernel.blocks))


def apply(session, *edits):
    return session.dispatch(dict(op="apply", edits=list(edits), base=session.revision))


class PhiSplit(unittest.TestCase):
    def test_widths_and_independent_saves(self):
        for w in (1, 2, 4):
            for count in (1, 2):
                with self.subTest(width=w, count=count):
                    k = rotate(w, count)
                    base = compile_kernel(k)
                    image = compile_kernel(k, phi_split=True)
                    a = image.allocation
                    self.assertEqual(len(a.phi_splits), count)
                    self.assertLess(len(image.ids), len(base.ids))
                    self.assertLessEqual(a.usage["R"], base.allocation.usage["R"])
                    self.assertFalse(a.spills)
                    image.machine.verify_schedule()
                    saves = {s.save for s in a.phi_splits}
                    after = {i.id: i for i in a.kernel.instructions}
                    self.assertEqual([i for i in after if i not in saves], [i.id for i in k.instructions])
                    for s in a.phi_splits:
                        self.assertEqual(image.ids.count(s.save), w)
                        self.assertEqual(a.bindings[s.current], a.bindings[s.incoming])
                        self.assertEqual(a.bindings[s.current], a.bindings[after[s.update].defs[0]])
                        self.assertEqual(a.bindings[s.save], a.bindings[s.target])
                        self.assertNotEqual(a.bindings[s.save], a.bindings[s.current])
                        self.assertEqual(a.bindings[s.save] % w, 0)
                        self.assertEqual(after[s.rewritten[0]].uses, (s.save, s.save))
                        self.assertIn(s.current, after[s.update].uses)

    def test_joint_recovery_and_divided_retry(self):
        # No single split can fit three independent recurrences in R0..R11.
        k = rotate(1, 3)
        for suffix in ("", "1", "2"):
            with self.assertRaises(AllocationError):
                compile_kernel(k, max_regs=12, phi_saves={"old" + suffix: "next" + suffix})
        result = compile_kernel(k, max_regs=12, phi_split=True)
        self.assertEqual(len(result.allocation.phi_splits), 3)
        self.assertEqual(result.allocation.usage["R"], 12)

        # One pin makes the joint proposal grow the register count.
        # The automatic retry keeps a profitable subset at the old limit.
        k = rotate(1, 2)
        pins = {"sum": 10}
        fixed = compile_kernel(k, pins=pins, phi_saves={"old": "next", "old1": "next1"})
        base = compile_kernel(k, pins=pins)
        auto = compile_kernel(k, pins=pins, phi_split=True)
        self.assertGreater(fixed.allocation.usage["R"], base.allocation.usage["R"])
        self.assertEqual(auto.allocation.usage["R"], base.allocation.usage["R"])
        self.assertEqual(len(auto.allocation.phi_splits), 1)
        self.assertLess(len(auto.ids), len(base.ids))

    @GPU
    def test_preserve_through_backedges(self):
        for w, count in ((1, 2), (2, 2), (4, 2), (4, 16)):
            k = rotate(w, count)
            images = [compile_kernel(k, phi_split=True)]
            self.assertEqual(len(images[0].allocation.phi_splits), count)
            if count == 2:
                images.append(compile_kernel(k))
            for n in (1, 2, 3, 7, 33, 97):
                expected = []
                for j in range(count):
                    for lane in range(w):
                        a, b = 1 + lane + 13*j, 9
                        for _ in range(n):
                            a, b = a + b + 7, a
                        expected.append((2*b) & 0xffffffff)
                for image in images:
                    self.assertEqual(launch(image, [bytes(4*w*count), n]), [pack("I", expected)])

    def test_separate_header_and_latch(self):
        for anchor, owner in (("sum", 1), ("inc", 0)):
            image = compile_ir(split_loop(anchor), reorder=False, phi_split=True)
            split, = image.allocation.phi_splits
            self.assertEqual(len(split.loop), 2)
            self.assertEqual(split.block, split.loop[owner])
            self.assertIn(split.rewritten[-1], [i.id for i in image.allocation.kernel.blocks[2].instructions])

        ir = split_loop("sum")
        side_exit = ir.replace("br label %latch", """
            %skip = icmp eq i32 %n, 0
            br i1 %skip, label %exit, label %latch""")
        k = select_ir(ir)
        # Model another incoming edge, even if the source is unreachable.
        extra = Block("other", (), (k.blocks[2].id,))
        for variant in (select_ir(side_exit), replace(k, blocks=k.blocks + (extra,))):
            base = compile_kernel(variant)
            auto = compile_kernel(variant, phi_split=True)
            self.assertFalse(auto.allocation.phi_splits)
            self.assertEqual(auto.cubin, base.cubin)

    @GPU
    def test_ir_repeated_read_after_update(self):
        images = [compile_ir(ir, reorder=False, phi_split=True)
                  for ir in (IR, split_loop("sum"), split_loop("inc"))]
        self.assertTrue(all(c.allocation.phi_splits for c in images))
        a, b, expected = 29, 7, []
        for n in range(1, 72):
            a, b = (a + (b ^ 37)) & 0xffffffff, a
            expected.append((a ^ (2*b)) & 0xffffffff)
            if n in (1, 2, 8, 71):
                for image in images:
                    self.assertEqual(launch(image, [bytes(4*n), n]), [pack("I", expected)])

    def test_budget_and_spill_recovery(self):
        for w in (1, 2, 4):
            k, limit = rotate(w), 3*w + 3
            with self.assertRaisesRegex(AllocationError, "aligned R group"):
                compile_kernel(k, max_regs=limit)
            spilled = compile_kernel(k, max_regs=limit, spill=True)
            self.assertGreater(spilled.allocation.frame_size, 0)
            for spill in (False, True):
                image = compile_kernel(k, max_regs=limit, spill=spill, phi_split=True)
                self.assertEqual(len(image.allocation.phi_splits), 1)
                self.assertLessEqual(image.allocation.usage["R"], limit)
                self.assertEqual(image.allocation.frame_size, 0)
        with self.assertRaisesRegex(AllocationError, "pressure"):
            compile_kernel(rotate(), max_regs=2, phi_split=True)

    def test_no_extra_pressure_to_save_a_move(self):
        # In this order the proposed save overlaps another address.
        k = order(select_ir(IR))
        for options in ({}, {"max_regs": 10}, {"max_regs": 10, "spill": True}):
            base = compile_kernel(k, **options)
            auto = compile_kernel(k, phi_split=True, **options)
            self.assertFalse(auto.allocation.phi_splits)
            self.assertEqual(auto.cubin, base.cubin)

    def test_bindings_and_one_shot_reservations(self):
        k = rotate()
        a = compile_kernel(k, phi_split=True, reserved={"R": iter([0])},
                           pins={"prev.in": 8, "prev": 8}).allocation
        self.assertEqual(len(a.phi_splits), 1)
        self.assertEqual(a.bindings["prev.in"], 8)
        self.assertFalse(any(a.bindings[v] == 0 for v, r in a.kernel.regs.items() if r.file == "R"))
        for opts in (dict(pins={"cur": 4}), dict(required_reuse={("next", 0): "Ra"})):
            base = compile_kernel(k, **opts)
            auto = compile_kernel(k, phi_split=True, **opts)
            self.assertFalse(auto.allocation.phi_splits)
            self.assertEqual(base.cubin, auto.cubin)
        with self.assertRaisesRegex(AllocationError, "reservation"):
            compile_kernel(k, phi_split=True, pins={"out": 0}, reserved={"R": iter([1])})

    def test_proof_boundaries(self):
        k = rotate()
        entry, loop, done = k.blocks
        escaped = replace(done, instructions=(Inst("use", "MOV RZ,$0", uses=("cur",)),) + done.instructions)
        again = replace(loop, instructions=loop.instructions[:4] + (Inst("overwrite", "MOV32I $0,5", ("cur",)),)
                        + loop.instructions[4:])
        for variant in (
            changed(k, "next", early=True), changed(k, "next", effect="inline"),
            changed(k, "next", text="@PT " + loop.instructions[3].text),
            changed(k, "late", effect="fence"), changed(k, "late", uses=("cur", "prev")),
            changed(k, "late", ties=((0, 0),), uses=("sum", "cur")),
            changed(k, "storeprev", copy=False), changed(k, "old", copy=False),
            changed(k, "storecur", uses=("prev",)),  # simultaneous exchange
            replace(k, blocks=(entry, loop, escaped)), replace(k, blocks=(entry, again, done)),
            replace(k, regs=k.regs | {".phi.save.cur": Reg()}),
        ):
            with self.subTest(next=variant.blocks[1].instructions[3]):
                base = compile_kernel(variant)
                auto = compile_kernel(variant, phi_split=True)
                self.assertEqual(base.cubin, auto.cubin)
                self.assertFalse(auto.allocation.phi_splits)
                with self.assertRaisesRegex(AllocationError, "no eligible"):
                    compile_kernel(variant, phi_saves={"old": "next"})

    def test_options(self):
        with self.assertRaisesRegex(ValueError, "phi_split"):
            compile_kernel(rotate(), phi_split="yes")
        with self.assertRaises(ValueError):
            Session(rotate(), phi_split=1)
        for value in ([], {"old": None}, {"next": "next"}, {"old": "late"}):
            with self.assertRaises(ValueError):
                compile_kernel(rotate(), phi_saves=value)

    def test_cli(self):
        cli = run_cli("-", "--no-order", "--phi-split", "--emit", "check", data=IR.encode())
        self.assertEqual(cli.returncode, 0, cli.stderr)
        result = json.loads(cli.stdout)
        self.assertTrue(result["options"]["phi_split"])
        record, = result["allocation"]["phi_splits"]
        pc, = record["pcs"]
        self.assertEqual(result["rows"][pc]["id"], record["save"])
        self.assertEqual(result["rows"][pc]["origin"], "PHI_SAVE")
