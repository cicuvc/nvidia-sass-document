"""CPU-only checks for the sm_120 machine register allocator."""

import unittest
from random import Random

from sassllvm.allocation import AllocationError, LiveConflict, RegisterPressureError, allocate
from sassllvm.allocation_analysis import live_out
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.render import render


def single(regs, *instructions):
    return Kernel("test", (), regs, (Block("entry", instructions),))


def read(*values):
    return Inst("consume", "", uses=values)


class AllocationTests(unittest.TestCase):
    def test_tuple_alignment_reservations_and_pressure(self):
        regs = {"a": Reg("R", 4), "b": Reg("R", 2), "c": Reg(),
                "p": Reg("P"), "u": Reg("UR", 2)}
        kernel = single(regs, read(*regs))
        result = allocate(kernel, max_regs=8, reserved={"R": (1, 240), "UR": (1,)},
                          pins={"p": 0, "c": 0})
        self.assertEqual(result.bindings, {"a": 4, "b": 2, "c": 0, "p": 0, "u": 2})
        self.assertEqual(result.pressure, {"R": 7, "P": 1, "UR": 2})
        self.assertEqual(result.usage, {"R": 8, "P": 1, "UR": 4})
        self.assertEqual(result.peak_at["R"], "consume")
        self.assertIs(result.kernel, kernel)

    def test_fragmentation_not_just_high_water_mark(self):
        kernel = single({"a": Reg("R", 4)}, read("a"))
        with self.assertRaisesRegex(RegisterPressureError, "aligned"):
            allocate(kernel, reserved={"R": (3, 5)}, max_regs=8)

    def test_repair_before_spilling(self):
        # The naive low-first coloring picks {R0,R1} for the pair, then
        # leaves just R3 for two live scalars. Move the pair onto R2/R3
        # where it dies in time for the pinned definition.
        regs = {"pair": Reg("R", 2), "a": Reg(), "b": Reg(), "fixed": Reg()}
        kernel = single(regs, Inst("pair", "", ("pair",)), Inst("a", "", ("a",)),
                        Inst("b", "", ("b",)), Inst("end_pair", "", uses=("pair",)),
                        Inst("fixed", "", ("fixed",)), read("a", "b", "fixed"))
        result = allocate(kernel, max_regs=4, pins={"fixed": 2}, spill=True)
        self.assertEqual(result.bindings["pair"], 2)
        self.assertEqual({result.bindings["a"], result.bindings["b"]}, {0, 1})
        self.assertIs(result.kernel, kernel)
        self.assertFalse(result.spills)

    def test_alternate_coloring_on_exhausted_eviction_chain(self):
        # A minimized interval fixture from a known valid assignment. A
        # positive index starts a range and its negative ends it. All other
        # values are consumed together at the end of the block.
        widths = (1, 1, 1, 4, 1, 1, 1, 4, 1, 1, 2, 1, 1, 1, 1, 1, 4)
        regs = {f"v{i:02}": Reg("R", width) for i, width in enumerate(widths, 1)}
        ops, live = [], set()
        for event in (1, 2, 3, 4, 5, 6, 7, -5, 8, -8, 9, -7, 10, 11, -4, 12,
                      -10, 13, 14, 15, 16, -11, -9, 17):
            v = f"v{abs(event):02}"
            if event > 0:
                live.add(v)
                ops.append(Inst(v, "", (v,)))
            else:
                live.remove(v)
                ops.append(Inst("end." + v, "", uses=(v,)))
        kernel = single(regs, *ops, read(*sorted(live)))
        pins = {"v05": 14, "v10": 6, "v13": 6}
        a = allocate(kernel, max_regs=16, reserved={"R": (10,)}, pins=pins, spill=True)
        self.assertIs(a.kernel, kernel)
        self.assertTrue(pins.items() <= a.bindings.items())

    def test_color_known_feasible_intervals(self):
        # Generate the intervals from a valid physical placement, then hide
        # most of the colors from the allocator. Includes fragmented windows,
        # different tuple widths, dead defs, and pins at both ends.
        rng = Random(19)
        for case in range(300):
            available = rng.randrange(5, 13)
            reserved = {rng.randrange(available)} if case % 2 else set()
            regs, live, pins, ops = {}, {}, {}, []
            for i in range(rng.randrange(3, 18)):
                v = f"v{i}"
                width = rng.choice((1, 1, 2, 4))
                legal = [b for b in range(0, available - width + 1, width)
                         if reserved.isdisjoint(range(b, b + width))]
                if not legal:
                    continue
                base = rng.choice(legal)
                placement = set(range(base, base + width))
                for prev in list(live):
                    if placement & live[prev] or rng.random() < 0.07:
                        ops.append(Inst(f"end.{prev}", "", uses=(prev,)))
                        del live[prev]
                regs[v], live[v] = Reg("R", width), placement
                ops.append(Inst(v, "", (v,)))
                if rng.random() < 0.25:
                    pins[v] = base
            kernel = single(regs, *ops)
            with self.subTest(case=case):
                a = allocate(kernel, max_regs=available, pins=pins,
                             reserved={"R": tuple(reserved)})
                self.assertLessEqual(a.usage["R"], available)
                self.assertTrue(pins.items() <= a.bindings.items())

    def test_last_use_can_be_destructive(self):
        regs = {"x": Reg(), "y": Reg()}
        kernel = single(regs, Inst("add", "", ("y",), ("x",)), read("y"))
        result = allocate(kernel, max_regs=1)
        self.assertEqual(result.pressure["R"], 1)
        self.assertEqual(result.bindings, {"x": 0, "y": 0})

    def test_early_clobber_and_ties(self):
        regs = {"x": Reg(), "y": Reg(), "z": Reg()}
        kernel = single(regs, Inst("asm", "", ("y",), ("x", "z"), early=True,
                                   ties=((0, 0),)), read("y"))
        result = allocate(kernel, pins={"y": 1}, max_regs=2)
        self.assertEqual(result.bindings, {"x": 1, "y": 1, "z": 0})
        self.assertEqual(result.pressure["R"], 2)
        with self.assertRaisesRegex(AllocationError, "inconsistent"):
            allocate(kernel, pins={"x": 0, "y": 1})
        with self.assertRaises(LiveConflict):
            allocate(kernel, pins={"y": 1, "z": 1})
        early = single(regs, Inst("asm", "", ("y",), ("x", "z"), early=True))
        with self.assertRaisesRegex(RegisterPressureError, "asm.*3 words"):
            allocate(early, max_regs=2)

    def test_live_past_tie_requires_copy(self):
        kernel = single({"x": Reg(), "y": Reg()},
                        Inst("asm", "", ("y",), ("x",), ties=((0, 0),)),
                        read("x"))
        with self.assertRaisesRegex(LiveConflict, "asm.*private input copy"):
            allocate(kernel)

    def test_dead_defs_clobber_sibling_outputs_and_live_data(self):
        kernel = single({"a": Reg("R", 2), "b": Reg(), "c": Reg()},
                        Inst("pair", "", ("a", "b")), read("c"))
        self.assertEqual(allocate(kernel).pressure["R"], 4)
        for v in ("b", "c"):
            with self.assertRaisesRegex(LiveConflict, "pair.*R5"):
                allocate(kernel, pins={"a": 4, v: 5})

    def test_loop_backedge_with_empty_block(self):
        kernel = Kernel("loop", (), {"x": Reg(), "tmp": Reg(), "p": Reg("P")}, (
            Block("entry", (Inst("init", "", ("x",)),), ("loop",)),
            Block("loop", (Inst("use", "", uses=("x",)), Inst("temp", "", ("tmp",)),
                           Inst("ctl", "", uses=("p",))), ("empty", "exit")),
            Block("empty", (), ("loop",)),
            Block("exit", ())))
        with self.assertRaisesRegex(LiveConflict, "temp.*R9"):
            allocate(kernel, pins={"x": 9, "tmp": 9})
        self.assertEqual(allocate(kernel).pressure["R"], 2)
        self.assertEqual(live_out(kernel), {"entry": {"x", "p"}, "loop": {"x", "p"},
                                            "empty": {"x", "p"}, "exit": set()})

    def test_disjoint_arms_can_share_and_phi_is_defined_on_both_edges(self):
        kernel = Kernel("if", (), {v: Reg() for v in ("lhs", "rhs", "phi")}, (
            Block("entry", (), ("left", "right")),
            Block("left", (Inst("x", "", ("lhs",)), Inst("l", "", ("phi",), ("lhs",))),
                  ("join",)),
            Block("right", (Inst("y", "", ("rhs",)), Inst("r", "", ("phi",), ("rhs",))),
                  ("join",)),
            Block("join", (read("phi"),))))
        self.assertEqual(allocate(kernel, max_regs=1).usage["R"], 1)

    def test_partial_write_preserves_old_value(self):
        kernel = single({"x": Reg(), "y": Reg(), "p": Reg("P")},
                        Inst("load", "", ("y",)),
                        Inst("predicated", "", ("x",), ("p", "x", "y")), read("x"))
        with self.assertRaises(LiveConflict):
            allocate(kernel, pins={"x": 3, "y": 3})

    def test_coalescing_preserves_pins_and_bank_constraints(self):
        kernel = single({v: Reg() for v in ("src", "tmp", "dst", "other")},
                        Inst("x", "MOV32I $0,1", ("src",)),
                        Inst("y", "MOV32I $0,2", ("other",)),
                        Inst("copy1", "MOV $0,$1", ("tmp",), ("src",), copy=True),
                        Inst("copy2", "MOV $0,$1", ("dst",), ("tmp",), copy=True),
                        Inst("sum", "FADD RZ,$0,$1", uses=("other", "dst")),
                        Inst("end", "EXIT", effect="branch"))
        a = allocate(kernel, pins={"src": 4})
        self.assertEqual(a.coalesced, ("copy1", "copy2"))
        for v in ("src", "tmp", "dst"):
            self.assertEqual(a.bindings[v], 4)
        self.assertEqual(a.bindings["other"] % 2, 1)
        self.assertEqual(render(kernel, a.bindings)[1], ("x", "y", "sum", "end"))
        b = allocate(kernel, pins={"src": 4, "dst": 6})
        self.assertEqual(len(b.coalesced), 1)
        self.assertEqual(b.bindings["src"], 4)
        self.assertEqual(b.bindings["dst"], 6)

    def test_live_tied_input_keeps_its_copy(self):
        kernel = single({v: Reg() for v in ("src", "tmp", "dst")},
                        Inst("x", "MOV32I $0,1", ("src",)),
                        Inst("copy", "MOV $0,$1", ("tmp",), ("src",), copy=True),
                        Inst("asm", "IADD $0,PT,$1,1", ("dst",), ("tmp",),
                             "inline", ties=((0, 0),)),
                        Inst("sum", "IADD RZ,PT,$0,$1", uses=("src", "dst")))
        a = allocate(kernel)
        self.assertEqual(a.coalesced, ())
        self.assertEqual(a.bindings["tmp"], a.bindings["dst"])
        self.assertNotEqual(a.bindings["src"], a.bindings["dst"])

    def test_register_files_and_capacity(self):
        for file, count in (("R", 254), ("UR", 80), ("P", 7)):
            regs = {str(i): Reg(file) for i in range(count)}
            self.assertEqual(allocate(single(regs, read(*regs))).usage[file], count)
            regs["extra"] = Reg(file)
            with self.assertRaisesRegex(RegisterPressureError, file + " pressure"):
                allocate(single(regs, read(*regs)), spill_predicates=False)
            if file == "P":
                with self.assertRaisesRegex(RegisterPressureError, "8 simultaneous P words"):
                    allocate(single(regs, read(*regs)))

    def test_infeasible_peak_reports_full_witness(self):
        regs = {f"v{i}": Reg() for i in range(1024)}
        ops = [Inst(f"def.{v}", "", (v,)) for v in regs]
        ops.extend(Inst(f"read.{v}", "", uses=(v,)) for v in regs)
        with self.assertRaisesRegex(RegisterPressureError, "requires 1024 words") as ctx:
            allocate(single(regs, *ops))
        self.assertEqual(set(ctx.exception.values), set(regs))

    def test_bad_requests(self):
        kernel = single({"r": Reg("R", 2)}, read("r"))
        for kwargs in ({"pins": {"r": 1}}, {"pins": {"r": -2}}, {"pins": {"r": 254}},
                       {"pins": {"other": 0}}, {"pins": {"r": 0}, "reserved": {"R": (1,)}},
                       {"max_regs": 255}, {"max_regs": True}, {"reserved": {"P": (7,)}},
                       {"reserved": {"X": (1,)}}, {"spill_predicates": 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(AllocationError):
                allocate(kernel, **kwargs)
        for bad in (single({"x": Reg("P", 2)}, read("x")),
                    single({"x": Reg()}, read("y")),
                    single({"x": Reg()}, Inst("asm", "", ("x",), ties=((0, 0),))),
                    single({"x": Reg(), "y": Reg("P")},
                           Inst("asm", "", ("x",), ("y",), ties=((0, 0),))),
                    Kernel("bad", (), {}, (Block("b", (), ("unknown",)),))):
            with self.subTest(kernel=bad), self.assertRaises(AllocationError):
                allocate(bad)


if __name__ == "__main__":
    unittest.main()
