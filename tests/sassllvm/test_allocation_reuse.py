"""Hard collector reuse constraints with pins and full register windows."""
from itertools import permutations, product
import unittest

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
