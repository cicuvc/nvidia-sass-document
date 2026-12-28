"""Hard collector reuse constraints with pins and full register windows."""
from dataclasses import replace
from itertools import permutations, product
import unittest
from unittest.mock import patch

from sassllvm.allocation import allocate
from sassllvm.allocation_collectors import CollectorDemand
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel
from sassllvm.reuse import ReuseError
from test_codegen_gpu import GPU, launch, pack


def stream(names):
    regs = {v: Reg() for v in sorted(set(names))}
    defs = tuple(Inst(v, "MOV32I $0,1", (v,)) for v in regs)
    reads = tuple(Inst(f"use{i}", "MOV RZ,$0", uses=(v,)) for i, v in enumerate(names))
    body = defs + reads + (Inst("end", "EXIT", effect="branch"),)
    return Kernel("collect", (), regs, (Block("entry", body),))


FIRST = {("use0", 0): ("Rb",)}


def constants(names):
    k = stream(names)
    ops = tuple(replace(i, remat=True) if i.defs else i for i in k.instructions)
    return replace(k, blocks=(Block("entry", ops),))


class SplitReuse(unittest.TestCase):
    def test_keep_marked_input_through_rematerialization_or_spilling(self):
        k = constants("abcbacba")
        for remat in (True, False):
            # Splitting a is cheaper, but would overwrite its retained Rb.
            # The retry must see the same one-shot reservation as the first
            # attempt. It can keep a by splitting b and c instead.
            with patch("sassllvm.pipeline.allocate", wraps=allocate) as attempts:
                image = compile_kernel(k, max_regs=4, reserved={"R": iter((0, 1))},
                                       spill=not remat, rematerialize=remat,
                                       required_reuse=FIRST, reuse=False)
            self.assertEqual(attempts.call_count, 2)
            a = image.allocation
            self.assertEqual(set(a.rematerialized if remat else a.spills), {"b", "c"})
            for v, base in a.bindings.items():
                if a.kernel.regs[v].file == "R":
                    self.assertIn(base, (2, 3))
            pc = image.ids.index("use0")
            self.assertEqual(image.machine.instructions[pc].reuse_slots, ("Rb",))
            self.assertEqual(a.banks.instructions[image.ids.index("use4")].reused, (a.bindings["a"],))

    def test_impossible_retry_preserves_first_rejection(self):
        k = constants("abca")
        opts = dict(max_regs=1, required_reuse=FIRST, rematerialize=True, reuse=False)
        with patch("sassllvm.allocation_rewrite.reuse_retry_inputs", return_value=set()):
            with self.assertRaises(ReuseError) as original:
                compile_kernel(k, **opts)
        with patch("sassllvm.pipeline.allocate", wraps=allocate) as attempts:
            with self.assertRaises(ReuseError) as failed:
                compile_kernel(k, **opts)
        self.assertEqual(attempts.call_count, 2)
        self.assertEqual(failed.exception.code, "intervening-write")
        self.assertEqual(vars(failed.exception), vars(original.exception))

    def test_no_unrelated_retry(self):
        for names, budget, requirement in (
            ("abc", 1, FIRST),                    # a has no next read
            ("abca", 1, {("use0", 1): "Rb"}),   # no such part
            ("abca", 1, {("use0", 0): "Ra"}),   # no such slot
            ("abc", 3, FIRST),                    # no split
        ):
            with self.subTest(names=names, budget=budget, req=requirement):
                with patch("sassllvm.pipeline.allocate", wraps=allocate) as attempts:
                    with self.assertRaises(ReuseError):
                        compile_kernel(constants(names), max_regs=budget,
                                       rematerialize=True, required_reuse=requirement)
                self.assertEqual(attempts.call_count, 1)
        with patch("sassllvm.pipeline.allocate", wraps=allocate) as attempts:
            compile_kernel(constants("abca"), max_regs=2,
                           rematerialize=True, required_reuse=FIRST)
        self.assertEqual(attempts.call_count, 1)

    @GPU
    def test_retained_lane_value_reaches_consumer(self):
        template = constants("abcbacba")
        regs = template.regs | {"tid": Reg(), "dst": Reg("R", 2), "address": Reg("R", 2),
                                "desc": Reg("UR", 2), "x": Reg()}
        ops = [
            Inst("desc", "LDCU.64 $0,#spec_const(SLOT_DEFAULT_CDESC)", ("desc",)),
            Inst("dst", "LDC.64 $0,#param(out)", ("dst",)),
            Inst("tid", "S2R $0,SR_TID.X", ("tid",)),
            Inst("addr", "IMAD.WIDE.U32 $0,$1,4,$2", ("address",), ("tid", "dst")),
        ]
        for i in template.instructions:
            if i.id == "a":
                ops.append(replace(i, text="S2R $0,SR_TID.X"))
            elif i.id == "use4":
                ops.append(Inst("use4", "MOV $0,$1", ("x",), ("a",)))
                ops.append(Inst("store", "STG.E desc[$0][$1],$2",
                                uses=("desc", "address", "x"), effect="store"))
            else:
                ops.append(i)
        k = Kernel("collect", (("out", 8),), regs, (Block("entry", tuple(ops)),))
        for remat, mode in product((True, False), ("default", "tuned")):
            image = compile_kernel(k, pins={"address": 2}, max_regs=4, required_reuse=FIRST,
                                   spill=not remat, rematerialize=remat, schedule_mode=mode)
            self.assertEqual(launch(image, [bytes(512)], block=128), [pack("I", range(128))])


class OptionalReuse(unittest.TestCase):
    def test_multiple_intervening_reads(self):
        for names in ("abca", "accab", "abbbccca"):
            with self.subTest(reads=names):
                k = stream(names)
                opts = dict(pins={"a": 0, "b": 1})
                image = compile_kernel(k, **opts)
                a = image.allocation
                self.assertEqual(a.bindings["c"], 3)
                self.assertEqual(a.banks.cycles, a.initial_banks.cycles)
                self.assertEqual(a.banks.hot_cycles, a.initial_banks.hot_cycles - 1)
                self.assertIn("Rb", image.machine.instructions[image.ids.index("use0")].reuse_slots)
                for option in (dict(reuse=False), dict(bank_aware=False),
                               dict(max_regs=3), dict(reserved={"R": (3, 5)})):
                    unchanged = compile_kernel(k, **opts, **option)
                    self.assertEqual(unchanged.allocation.bindings["c"], 2)
                    pc = unchanged.ids.index("use0")
                    self.assertNotIn("Rb", unchanged.machine.instructions[pc].reuse_slots)

    def test_full_window_and_two_competing_hits(self):
        image = compile_kernel(stream("abcad"), pins={"a": 0, "b": 1}, max_regs=4)
        self.assertEqual(image.allocation.bindings, {"a": 0, "b": 1, "c": 3, "d": 2})
        # Moving c to the opposite bank would preserve a at use5 but
        # evict b at use4. Keep the original coloring in a tie.
        same = compile_kernel(stream("abccba"), pins={"a": 0, "b": 1})
        self.assertEqual(same.allocation.bindings["c"], 2)
        self.assertEqual(same.allocation.banks, same.allocation.initial_banks)

    def test_overwrite_or_guard_breaks_a_reuse_chain(self):
        plain = stream("abca")
        for barrier in (Inst("replace", "MOV32I $0,7", ("a",)),
                        Inst("guard", "@$0 MOV RZ,RZ", uses=("p",))):
            with self.subTest(barrier=barrier.id):
                ops = plain.instructions
                regs = plain.regs
                if barrier.id == "guard":
                    regs = regs | {"p": Reg("P")}
                    ops = (Inst("pred", "ISETP.EQ.AND $0,PT,RZ,RZ,PT", ("p",)), *ops)
                block = Block("entry", (*ops[:-2], barrier, *ops[-2:]))
                k = Kernel("collect", (), regs, (block,))
                image = compile_kernel(k, pins={"a": 0, "b": 1})
                self.assertEqual(image.allocation.bindings["c"], 2)
                self.assertNotIn("Rb", image.machine.instructions[image.ids.index("use0")].reuse_slots)

    def test_full_window_bounds_optional_exchange_scoring(self):
        count = 80
        regs = {f"v{i:02}": Reg() for i in range(count)}
        defs = [Inst(v, "MOV32I $0,1", (v,)) for v in regs]
        indices = (j % count for i in range(count) for j in (i, i+3, i+6, i))
        reads = [Inst(f"r{i}", "MOV RZ,$0", uses=(f"v{n:02}",))
                 for i, n in enumerate(indices)]
        ops = (*defs, *reads, Inst("end", "EXIT", effect="branch"))
        k = Kernel("dense", (), regs, (Block("entry", ops),))
        calls = 0
        score = CollectorDemand.delta

        def counted(model, colors, flips):
            nonlocal calls
            calls += 1
            return score(model, colors, flips)

        with patch.object(CollectorDemand, "delta", counted):
            a = allocate(k, max_regs=count)
        self.assertEqual(len(set(a.bindings.values())), count)
        self.assertLess(a.banks.hot_cycles, a.initial_banks.hot_cycles)
        self.assertLessEqual(calls, 1 + 4 * 16 * count)


class HardReuse(unittest.TestCase):
    def test_explicit_mark_takes_priority_over_lower_read_cost(self):
        k = stream("acab")
        ops = (*k.instructions[:-2], Inst("sum", "FADD RZ,$0,$1", uses=("a", "b")),
               k.instructions[-1])
        k = Kernel(k.name, (), k.regs, (Block("entry", ops),))
        pins = {"b": 1, "c": 2}
        for reuse, mode in product((False, True), ("default", "tuned")):
            image = compile_kernel(k, pins=pins, required_reuse=FIRST, reuse=reuse, schedule_mode=mode)
            a = image.allocation
            self.assertEqual(a.bindings, {"a": 3, "b": 1, "c": 2})
            self.assertEqual(a.banks.cycles, a.initial_banks.cycles + 1)
            self.assertIn("Rb", image.machine.instructions[image.ids.index("use0")].reuse_slots)
        # The next legal odd register is outside the initial ELF allocation.
        opts = dict(pins=pins, required_reuse=FIRST, reserved={"R": (3, 5)})
        self.assertEqual(compile_kernel(k, max_regs=8, **opts).allocation.bindings["a"], 7)
        with self.assertRaises(ReuseError):
            compile_kernel(k, max_regs=7, **opts)
        with self.assertRaises(ReuseError):
            compile_kernel(k, bank_aware=False, **opts)

    def test_full_window_moves_an_unrelated_occupant(self):
        k = stream("abcad")
        image = compile_kernel(k, pins={"a": 0}, max_regs=4, required_reuse=FIRST)
        colors = image.allocation.bindings
        self.assertEqual(colors["a"], 0)
        self.assertEqual({colors["b"], colors["c"]}, {1, 3})
        self.assertEqual(colors["d"], 2)

    def test_flip_component_in_an_uneven_window(self):
        # One odd and two even words are available. The least-change
        # orientation wants two odd words and must be reversed.
        image = compile_kernel(stream("abca"), max_regs=3, required_reuse=FIRST)
        self.assertEqual(image.allocation.bindings["a"], 1)

    def test_skip_overfull_orientations_for_independent_marks(self):
        # ABCA needs one word of one parity and two of the other. Each
        # remaining component needs one of each. Trying all eight possible
        # suffixes with the wrong first choice consumes the whole budget.
        names = "abca" + "ded" + "fgf" + "hih"
        required = {(f"use{i}", 0): ("Rb",) for i in (0, 4, 7, 10)}
        plain = stream(names)
        ops = (Inst("pair", "MOV32I ${0:0},0; MOV32I ${0:1},1", ("pair",)),
               *plain.instructions[:-1], Inst("read", "MOV RZ,${0:0}", uses=("pair",)),
               plain.instructions[-1])
        wide = Kernel("collect", (), plain.regs | {"pair": Reg("R", 2)}, (Block("entry", ops),))
        for k, budget, opts, bank in (
            (plain, 9, {}, 1),
            (plain, 10, {"reserved": {"R": (0,)}}, 0),
            (stream(names + "jk"), 11, {"pins": {"j": 0, "k": 2}}, 0),
            (wide, 11, {}, 1),
        ):
            image = compile_kernel(k, max_regs=budget, required_reuse=required, reuse=False, **opts)
            self.assertEqual(image.allocation.bindings["a"] & 1, bank)
            for site, _ in required:
                self.assertIn("Rb", image.machine.instructions[image.ids.index(site)].reuse_slots)
        with self.assertRaises(ReuseError):
            compile_kernel(plain, max_regs=11, reserved={"R": (1, 3)}, required_reuse=required)

    def test_conflicting_or_unavailable_marks_keep_the_original_diagnostic(self):
        for k, requirements, pins in (
            (stream("abcab"), FIRST | {("use1", 0): ("Rb",)}, {}),
            (stream("abca"), FIRST, {"a": 0, "b": 2}),
            (stream("abc"), FIRST, {}),
            (stream("abca"), {("use0", 2): ("Rb",)}, {}),
        ):
            opts = dict(required_reuse=requirements, pins=pins)
            with self.assertRaises(ReuseError) as before:
                compile_kernel(k, bank_aware=False, **opts)
            with self.assertRaises(ReuseError) as after:
                compile_kernel(k, **opts)
            self.assertEqual(str(before.exception), str(after.exception))

    def test_two_marks_against_all_legal_colorings(self):
        # The final four reads make every input simultaneously live.
        # Enumerate all six assignments with a fixed at R0.
        layouts = [dict(zip("abcd", (0, *p))) for p in permutations((1, 2, 3))]
        required = FIRST | {("use1", 0): ("Rb",)}
        for prefix in product("abcd", repeat=3):
            names = "".join(prefix) + "abcd"
            pairs = {(names[i], v) for i in (0, 1)
                     for v in names[i + 1:names.index(names[i], i + 1)]}
            legal = [c for c in layouts if all((c[x] ^ c[y]) & 1 for x, y in pairs)]
            opts = dict(pins={"a": 0}, max_regs=4, required_reuse=required, reuse=False)
            with self.subTest(names=names):
                if legal:
                    image = compile_kernel(stream(names), **opts)
                    self.assertIn(image.allocation.bindings, legal)
                else:
                    with self.assertRaises(ReuseError):
                        compile_kernel(stream(names), **opts)

    @GPU
    def test_dynamic_source_survives_two_intervening_reads(self):
        regs = {v: Reg() for v in "abcdx"}
        regs.update(addr=Reg("R", 2), dst=Reg("R", 2), desc=Reg("UR", 2))
        ops = (
            Inst("desc", "LDCU.64 $0,#spec_const(SLOT_DEFAULT_CDESC)", ("desc",)),
            Inst("dst", "LDC.64 $0,#param(dst)", ("dst",)),
            Inst("a", "S2R $0,SR_TID.X", ("a",)),
            Inst("addr", "IMAD.WIDE.U32 $0,$1,4,$2", ("addr",), ("a", "dst")),
            *(Inst(v, f"MOV32I $0,{i+300}", (v,)) for i, v in enumerate("bcd")),
            Inst("pair", "MOV RZ,$0; MOV RZ,$1", uses=("d", "a"), effect="inline"),
            Inst("b1", "MOV RZ,$0", uses=("b",)),
            Inst("c1", "MOV RZ,$0", uses=("c",)),
            Inst("x", "MOV $0,$1", ("x",), ("a",)),
            Inst("d1", "MOV RZ,$0", uses=("d",)),
            Inst("store", "STG.E desc[$0][$1],$2", uses=("desc", "addr", "x"), effect="store"),
            Inst("exit", "EXIT", effect="branch"),
        )
        k = Kernel("collect", (("dst", 8),), regs, (Block("entry", ops),))
        for reuse, mode in product((False, True), ("default", "tuned")):
            image = compile_kernel(k, pins={"a": 0, "addr": 4}, max_regs=6,
                                   required_reuse={("pair", 1): ("Rb",)},
                                   reuse=reuse, schedule_mode=mode)
            producer = image.ids.index("pair") + 1
            self.assertIn("Rb", image.machine.instructions[producer].reuse_slots)
            self.assertEqual(launch(image, [bytes(512)], block=128), [pack("I", range(128))])
