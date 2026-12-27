"""Equal-value copies may share a register even across overlapping reads."""

from dataclasses import replace
from itertools import permutations
import re
import unittest

from sassllvm.allocation import AllocationError, LiveConflict, RegisterPressureError, allocate
from sassllvm.lower import _copy
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel, retain_sites
from sassllvm.render import render


def constant(v, width=1):
    text = "; ".join(f"MOV32I ${{0:{n}}},{n + 1}" for n in range(width))
    return Inst("seed." + v, text, (v,), remat=True)


def read(v):
    return Inst("read." + v, "MOV RZ,$0", uses=(v,))


def kernel(regs, *ops):
    return Kernel("test", (), regs, (Block("entry", (*ops, Inst("exit", "EXIT", effect="branch"))),))


def overlapping(width=1):
    regs = {v: Reg("R", width) for v in ("src", "dup")}
    uses = tuple(Inst(f"use{n}", f"IADD RZ,PT,${{0:{n}}},${{1:{n}}}", uses=("src", "dup"))
                 for n in range(width))
    return kernel(regs, constant("src", width), _copy("dup", "dup", "src", regs), *uses)


class CompatibleCopies(unittest.TestCase):
    def test_live_alias_has_one_group_and_a_shared_pin(self):
        for width in (1, 2, 4):
            k = overlapping(width)
            tight = compile_kernel(k, max_regs=width)
            a = tight.allocation
            self.assertEqual(a.pressure["R"], width)
            self.assertEqual(a.copy_aliases, {"dup": "src"})
            self.assertFalse(a.word_aliases)
            self.assertEqual(a.coalesced, ("dup",))
            self.assertNotIn("dup", tight.ids)
            pinned = allocate(k, pins={"src": 8, "dup": 8})
            self.assertEqual(pinned.copy_aliases, a.copy_aliases)
            self.assertEqual(pinned.bindings, {"src": 8, "dup": 8})
            separate = allocate(k, pins={"src": 0, "dup": 8})
            self.assertFalse(separate.copy_aliases)
            self.assertFalse(separate.coalesced)

    def test_other_register_files(self):
        for reg, init, move, consume, limit in (
            (Reg("P"), "ISETP.NE.AND $0,PT,RZ,1,PT", "PLOP3.LUT $0,$1,PT,PT,0xf0",
             "PLOP3.LUT PT,$0,$1,PT,0xc0", 7),
            (Reg("UR", 2), "LDCU.64 $0,#spec_const(SLOT_DEFAULT_CDESC)", "UMOV.64 $0,$1",
             "IADD RZ,PT,RZ,${0:0}; IADD RZ,PT,RZ,${1:1}", 80),
        ):
            k = kernel(dict(src=reg, dup=reg),
                       Inst("src", init, ("src",)),
                       Inst("dup", move, ("dup",), ("src",), copy=True),
                       Inst("test", consume, uses=("src", "dup")))
            image = compile_kernel(k, reserved={reg.file: tuple(range(reg.width, limit))})
            self.assertEqual(image.allocation.pressure[reg.file], reg.width)
            self.assertEqual(image.allocation.copy_aliases, {"dup": "src"})
            self.assertNotIn("dup", image.ids)

    def test_pin_only_applies_where_its_value_is_live(self):
        k = overlapping()
        seed, dup, use, _ = k.instructions
        regs = dict(k.regs, other=Reg())
        # The copy's required location holds another value before the
        # copy. Imposing it on the whole source lifetime would be illegal.
        k = kernel(regs, constant("other"), seed, read("other"), dup, use)
        image = compile_kernel(k, pins={"other": 1, "dup": 1}, max_regs=2, spill=True)
        self.assertFalse(image.allocation.copy_aliases)
        self.assertFalse(image.allocation.spills)
        self.assertIn("dup", image.ids)
        self.assertEqual(image.allocation.bindings["src"], 0)

    def test_equal_chain_with_distinct_hard_locations(self):
        regs = {v: Reg() for v in ("a", "b", "c")}
        k = kernel(regs, constant("a"), _copy("b", "b", "a", regs), _copy("c", "c", "b", regs),
                   Inst("sum", "IADD3 RZ,$0,$1,$2", uses=("a", "b", "c")))
        image = compile_kernel(k, pins={"a": 0, "b": 1, "c": 0}, max_regs=2)
        self.assertEqual(image.allocation.copy_aliases, {"c": "a"})
        self.assertEqual(image.allocation.pressure["R"], 2)
        self.assertIn("MOV R1, R0;", image.sass)
        self.assertIn("MOV R0, R1;", image.sass)

    def test_other_live_range_can_still_split(self):
        k = overlapping()
        seed, dup, use, _ = k.instructions
        k = kernel(dict(k.regs, other=Reg()), constant("other"), seed, dup, use, read("other"))
        for pins in (None, {"dup": 0, "src": 0}):
            for remat in (False, True):
                image = compile_kernel(k, pins=pins, max_regs=1, spill=True, rematerialize=remat)
                a = image.allocation
                self.assertEqual(a.copy_aliases, {"dup": "src"})
                self.assertEqual(a.rematerialized, ("other",) if remat else ())
                self.assertEqual(a.spills, {} if remat else {"other": -4})

    def test_retry_split_preserving_repeated_tuple_lanes(self):
        # Two extracts of lane 3 overlap. Splitting the parent or both
        # aliases first can make the final pair impossible in six words.
        from test_allocation_words import pack

        def lane(dest, n):
            return Inst(dest, f"MOV $0, ${{1:{n}}}", (dest,), ("v6",),
                        word_copies=((0, 0, 0, n),))

        regs = {f"v{n}": Reg() for n in (0, 1, 2, 4, 7, 8, 9, 14, 16)}
        regs.update(v6=Reg("R", 4), v17=Reg("R", 2))
        k = kernel(regs, *(constant(f"v{n}") for n in (0, 1, 2, 4)),
                   replace(pack(("v1", "v0", "v0", "v2")), id="s7", defs=("v6",)),
                   lane("v7", 3),
                   Inst("add", "IADD $0,PT,$1,$2", ("v8",), ("v7", "v0")),
                   _copy("dup", "v9", "v4", regs),
                   lane("v14", 3), lane("v16", 2),
                   replace(pack(("v8", "v16")), id="s22", defs=("v17",)),
                   read("v4"), read("v14"))
        with self.assertRaises(RegisterPressureError):
            allocate(k, max_regs=6)
        image = compile_kernel(k, max_regs=6, spill=True)
        self.assertLessEqual(image.allocation.usage["R"], 6)

    def test_redefinition_and_lock_break_equality(self):
        k = overlapping()
        seed, dup, use, _ = k.instructions
        for changed in ("src", "dup"):
            update = Inst("new", "MOV32I $0,42", (changed,))
            modified = kernel(k.regs, seed, dup, update, use)
            self.assertFalse(allocate(modified).copy_aliases)
            with self.assertRaises(LiveConflict):
                allocate(modified, pins={"src": 0, "dup": 0})
        locked = compile_kernel(retain_sites(k, {"dup"}))
        self.assertFalse(locked.allocation.copy_aliases)
        self.assertIn("dup", locked.ids)

    def test_false_identity_metadata_cannot_erase_an_operation(self):
        k = overlapping()
        seed, dup, use, _ = k.instructions
        for changes in (dict(text="IADD $0,PT,$1,1"), dict(effect="inline"),
                        dict(text="@P0 MOV $0,$1"), dict(text="MOV $0,$1; EXIT")):
            with self.assertRaisesRegex(AllocationError, "invalid identity"):
                allocate(kernel(k.regs, seed, replace(dup, **changes), use))

    def test_parallel_phi_cycles_preserve_original_sources(self):
        # Four loop PHIs. Execute the emitted MOVs across five backedges
        # for every permutation, observing all four words after each transfer.
        for permutation in permutations(range(4)):
            inputs = tuple(f"in{n}" for n in range(4))
            values = tuple(f"v{n}" for n in range(4))
            regs = {v: Reg() for v in inputs + values}
            initial = tuple(Inst(f"init{n}", f"MOV32I $0,{n}", (v,)) for n, v in enumerate(inputs))
            refresh = tuple(_copy("take" + v, v, src, regs) for v, src in zip(values, inputs))
            snapshot = tuple(_copy("save" + v, v, values[n], regs) for v, n in zip(inputs, permutation))
            probe = tuple(read(v) for v in values)
            k = Kernel("loop", (), regs, (Block("entry", initial, ("loop",)),
                                         Block("loop", refresh + probe + snapshot, ("loop",))))
            a = allocate(k, bank_aware=False)
            self.assertFalse(a.copy_aliases)
            code, _ = render(k, a.bindings)
            prefix, loop = code.split("#def_label(loop)")
            words = {int(r): int(v) for r, v in re.findall(r"MOV32I R(\d+),(\d+)", prefix)}
            ops = re.findall(r"MOV R(\d+|Z),\s*R(\d+)", loop)
            expected = list(range(4))
            for _ in range(5):
                got = []
                for dst, src in ops:
                    if dst == "Z":
                        got.append(words[int(src)])
                    else:
                        words[int(dst)] = words[int(src)]
                self.assertEqual(got, expected, permutation)
                expected = [expected[n] for n in permutation]
