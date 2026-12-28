"""A bypass edge and a loop backedge feed two equivalent PHI nodes."""

from dataclasses import replace
from itertools import product
import unittest

from sassllvm.allocation import LiveConflict, RegisterPressureError, allocate
from sassllvm.compiler import select_ir
from sassllvm.lower import _copy
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import order
from sassllvm.pipeline import compile_kernel, retain_sites
from test_codegen_gpu import GPU, TID, launch, pack


def value_loop():
    # Exercise the two snapshot/latch sources independently of MIR naming.
    regs = {v: Reg() for v in ("seed", "state.in", "state", "next", "out.in", "out")}
    def copy(block, dst, src):
        return _copy(f"{block}.{dst}", dst, src, regs)

    initial = (Inst("seed", "MOV32I $0,1", ("seed",)),
               copy("entry", "state.in", "seed"), copy("entry", "out.in", "seed"))
    body = (copy("loop", "state", "state.in"),
            Inst("next", "IADD $0,PT,$1,1", ("next",), ("state",)),
            copy("loop", "state.in", "next"), copy("loop", "out.in", "next"))
    final = (copy("done", "out", "out.in"), Inst("read", "MOV RZ,$0", uses=("out",)))
    return Kernel("loop", (), regs, (Block("entry", initial, ("loop", "done")),
                                     Block("loop", body, ("loop", "done")), Block("done", final)))


def loop_ir():
    return f"""
    {TID}
    define void @loop(ptr %out, ptr %src) {{
    entry:
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %i = zext i32 %t to i64
      %ptr = getelementptr i32, ptr %src, i64 %i
      %x = load i32, ptr %ptr
      %n = and i32 %t, 7
      %skip = icmp eq i32 %n, 0
      br i1 %skip, label %done, label %body
    body:
      %state = phi i32 [ %x, %entry ], [ %result, %body ]
      %step = phi i32 [ 0, %entry ], [ %next, %body ]
      %result = add i32 %state, 3
      %next = add i32 %step, 1
      %again = icmp ult i32 %next, %n
      br i1 %again, label %body, label %done
    done:
      %y = phi i32 [ %x, %entry ], [ %result, %body ]
      %p = getelementptr i32, ptr %out, i64 %i
      store i32 %y, ptr %p
      ret void
    }}
    """


def loop_bindings(k):
    src, = [i.defs[0] for i in k.instructions if i.origin == "LDG"]
    shared = {i.defs[0] for i in k.instructions if i.copy and i.uses == (src,)}
    values = {i.defs[0] for i in k.instructions if i.copy and i.uses[0] in shared}
    incoming = {i.uses[0] for i in k.instructions if i.copy and i.defs[0] in shared}
    return {v: 3 for v in shared | values | incoming}


def pair_loop():
    """Rotate three pairs. Two new pairs are born before their old values die."""
    regs = {f"{kind}{i}": Reg("R", 2)
            for kind in ("init", "phi", "in", "val") for i in range(3)}
    entry = [Inst(f"i{i}", "MOV32I ${0:0},1; MOV32I ${0:1},2", (f"init{i}",))
             for i in range(3)]
    entry.extend(_copy(f"seed{i}", f"in{i}", f"init{i}", regs) for i in range(3))
    body = [_copy(f"phi{i}", f"phi{i}", f"in{i}", regs) for i in range(3)]
    for src, dst in ((1, 2), (2, 0), (0, 1)):
        body.append(Inst(f"step{dst}", "IADD ${0:0},PT,${1:0},1; IADD ${0:1},PT,${1:1},1",
                         (f"val{dst}",), (f"phi{src}",)))
    body.extend(_copy(f"back{i}", f"in{i}", f"val{i}", regs) for i in range(3))
    return Kernel("rotate", (), regs, (Block("entry", tuple(entry), ("loop",)),
                                       Block("loop", tuple(body), ("loop",))))


class PhiCopies(unittest.TestCase):
    def test_recolor_noninterfering_pairs_together(self):
        a = allocate(pair_loop(), bank_aware=False, max_regs=8)
        self.assertGreaterEqual(len(a.coalesced), 7)
        self.assertNotEqual(a.bindings["val2"], a.bindings["phi2"])
        self.assertNotEqual(a.bindings["val0"], a.bindings["phi0"])
        self.assertTrue(all(base % 2 == 0 for base in a.bindings.values()))

    def test_pair_preference_cannot_force_spill_or_move_a_pin(self):
        # Both pins are legal, but contracting their entire transfer chains
        # would require two simultaneously live input pairs in R0:R1.
        for pins in ({"init0": 0, "val1": 0}, {"in1": 4, "phi1": 6}):
            a = allocate(pair_loop(), bank_aware=False, pins=pins, max_regs=8, spill=True)
            for v, base in pins.items():
                self.assertEqual(a.bindings[v], base)
            self.assertEqual(len({a.bindings[f"in{i}"] for i in range(3)}), 3)
            self.assertFalse(a.spills)
            self.assertEqual(a.frame_size, 0)

    def test_two_successors_need_one_word(self):
        k = value_loop()
        a = allocate(k, pins=dict.fromkeys(k.regs, 0), max_regs=1, bank_aware=False)
        self.assertEqual(a.pressure["R"], 1)
        self.assertEqual(a.copy_aliases["out.in"], "state.in")
        self.assertEqual(a.copy_aliases["next"], "state.in")
        self.assertEqual(a.copy_aliases["seed"], "state.in")
        self.assertEqual(set(a.coalesced), {i.id for i in k.instructions if i.copy})

    def test_one_matching_predecessor_is_insufficient(self):
        k = value_loop()
        entry, body, done = k.blocks
        last = body.instructions[-1]
        body = replace(body, instructions=body.instructions[:-1] + (replace(last, uses=("state",)),))
        k = replace(k, blocks=(entry, body, done))
        self.assertFalse(allocate(k, bank_aware=False).copy_aliases)
        with self.assertRaises(LiveConflict):
            allocate(k, pins={"state.in": 1, "out.in": 1}, bank_aware=False)

    def test_snapshot_cannot_clobber_a_previous_iteration(self):
        k = value_loop()
        entry, body, done = k.blocks
        read, _, save, other = body.instructions
        independent = Inst("next", "MOV32I $0,5", ("next",))
        # The new source is live before the old loop state is consumed.
        body = replace(body, instructions=(independent, read, save, other))
        k = replace(k, blocks=(entry, body, done))
        a = allocate(k, bank_aware=False)
        self.assertNotIn("next", a.copy_aliases)
        self.assertNotEqual(a.bindings["next"], a.bindings["state.in"])
        # Even an independent snapshot of the exit value before reading
        # the loop PHI forbids merging the two incoming temporaries.
        body = replace(body, instructions=(independent, other, read, save))
        modified = replace(k, blocks=(entry, body, done))
        with self.assertRaises(LiveConflict):
            allocate(modified, pins={"state.in": 1, "out.in": 1}, bank_aware=False)

    def test_locked_snapshot_and_distinct_pins(self):
        k = value_loop()
        protected = retain_sites(k, {"loop.out.in"})
        self.assertFalse(allocate(protected, bank_aware=False).copy_aliases)
        pinned = allocate(k, pins={"state.in": 1, "out.in": 2}, bank_aware=False)
        self.assertEqual(pinned.bindings["state.in"], 1)
        self.assertEqual(pinned.bindings["out.in"], 2)

    def test_split_preserves_common_phi_sources(self):
        k = value_loop()
        entry, body, done = k.blocks
        # Unrelated registers cross the backedge. The two PHI inputs
        # require shared storage, even when their sources have no pins.
        words = ("a", "b", "c")
        seeds = tuple(Inst(v, f"MOV32I $0,{n}", (v,), remat=True) for n, v in enumerate(words))
        reads = tuple(Inst(f"read.{v}", "MOV RZ,$0", uses=(v,)) for v in words)
        entry = replace(entry, instructions=entry.instructions + seeds)
        done = replace(done, instructions=done.instructions + reads)
        k = replace(k, regs=k.regs | dict.fromkeys(words, Reg()), blocks=(entry, body, done))
        pins = {"state.in": 0, "out.in": 0}
        with self.assertRaises(RegisterPressureError):
            allocate(k, pins=pins, max_regs=2)
        for remat in (False, True):
            a = allocate(k, pins=pins, max_regs=2, spill=True, rematerialize=remat)
            self.assertEqual(a.bindings["state.in"], a.bindings["out.in"])
            self.assertEqual(a.copy_aliases["out.in"], "state.in")
            self.assertEqual(a.usage["R"], 2)
            changed = set(a.rematerialized if remat else a.spills)
            self.assertEqual(len(changed), 2)
            self.assertTrue(changed <= set(words))
        with self.assertRaises(LiveConflict):
            allocate(retain_sites(k, {"loop.out.in"}), pins=pins, max_regs=2, spill=True)

    def test_selected_loop(self):
        k = select_ir(loop_ir())
        pins = loop_bindings(k)
        self.assertEqual(len(pins), 6)
        for strategy in ("source", "default", "pressure"):
            image = compile_kernel(order(k, pins=pins, strategy=strategy), pins=pins)
            self.assertTrue(image.allocation.copy_aliases)
            self.assertEqual({v: image.allocation.bindings[v] for v in pins}, pins)
            for inst in k.instructions:
                if inst.copy and inst.defs[0] in pins:
                    self.assertNotIn(inst.id, image.ids)

    @GPU
    def test_zero_and_nonzero_trip_counts_per_warp(self):
        k = select_ir(loop_ir())
        pins = loop_bindings(k)
        values = [(0xffffffff - n * 0x010101) & 0xffffffff for n in range(128)]
        data = pack("I", values)
        expected = pack("I", [(x + 3*(n & 7)) & 0xffffffff for n, x in enumerate(values)])
        options = ({}, {"max_regs": 4, "rematerialize": True}, {"max_regs": 4, "spill": True})
        for mode, strategy, opts in product(("default", "tuned"), ("source", "default", "pressure"),
                                            options):
            image = compile_kernel(order(k, pins=pins, strategy=strategy), pins=pins,
                                   schedule_mode=mode, **opts)
            self.assertEqual({v: image.allocation.bindings[v] for v in pins}, pins)
            self.assertEqual(launch(image, [bytes(512), data], block=128), [expected, data])
