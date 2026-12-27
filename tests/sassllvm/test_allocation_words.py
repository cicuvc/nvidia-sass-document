"""Coalescing scalar values with the physical lanes of aligned tuples."""

from dataclasses import replace
from itertools import permutations, product
import os
import unittest

from sassllvm.allocation import AllocationError, LiveConflict, allocate
from sassllvm.compiler import select_ir
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel, retain_sites
from sassllvm.render import render


def pack(names):
    text = "; ".join(f"MOV ${{0:{i}}}, ${i + 1}" for i in range(len(names)))
    return Inst("pack", text, ("tuple",), tuple(names), early=True,
                word_copies=tuple((0, i, i, 0) for i in range(len(names))))


def packed(width, *, repeated=False):
    inputs = tuple("s0" if repeated else f"s{i}" for i in range(width))
    regs = {v: Reg() for v in inputs}
    ops = [Inst(v, f"MOV32I $0,{i + 1}", (v,)) for i, v in enumerate(regs)]
    regs["tuple"] = Reg("R", width)
    ops.append(pack(inputs))
    for i in range(width):
        v = f"x{i}"
        regs[v] = Reg()
        ops.append(Inst(v, f"MOV $0, ${{1:{i}}}", (v,), ("tuple",),
                        word_copies=((0, 0, 0, i),)))
    ops.extend(Inst(f"read{i}", "MOV RZ,$0", uses=(f"x{i}",)) for i in range(width))
    ops.append(Inst("exit", "EXIT", effect="branch"))
    return Kernel("packed", (), regs, (Block("entry", tuple(ops)),))


def repacked(order=(0, 1, 2, 3), *, pressure=False):
    regs = {"q": Reg("R", 4), "lo": Reg("R", 2), "hi": Reg("R", 2), "last": Reg()}
    ops = []
    if pressure:
        regs["seed"] = Reg()
        ops.append(Inst("seed", "MOV32I $0,19", ("seed",), remat=True))
    quad = "; ".join(f"MOV32I ${{0:{i}}},{i + 1}" for i in range(4))
    ops.append(Inst("q", quad, ("q",)))
    for j, lane in enumerate(order):
        v = f"s{j}"
        regs[v] = Reg()
        ops.append(Inst(v, f"MOV $0,${{1:{lane}}}", (v,), ("q",), word_copies=((0, 0, 0, lane),)))
    for j, pair in enumerate(("lo", "hi")):
        move = pack((f"s{2*j}", f"s{2*j+1}"))
        ops.append(replace(move, id=pair, defs=(pair,)))
    ops.extend((
        Inst("last", "MOV $0,${1:1}", ("last",), ("hi",), word_copies=((0, 0, 0, 1),)),
        Inst("read", "IADD RZ,PT,${0:0},$1", uses=("lo", "last")),
    ))
    if pressure:
        ops.append(Inst("keep", "MOV RZ,${0:1}", uses=("q",)))
        ops.append(Inst("check", "MOV RZ,$0", uses=("seed",)))
    ops.append(Inst("exit", "EXIT", effect="branch"))
    return Kernel("unpack", (), regs, (Block("entry", tuple(ops)),))


class WordCopies(unittest.TestCase):
    def test_pairs_reuse_aligned_halves_and_flatten_later_extracts(self):
        for pins in ({"hi": 10}, {"s3": 11}, {"last": 11}):
            a = allocate(repacked(), pins=pins, max_regs=12)
            self.assertEqual(a.bindings["q"], 8)
            self.assertEqual(a.word_aliases["lo"], ("q", 0))
            self.assertEqual(a.word_aliases["hi"], ("q", 2))
            self.assertEqual(a.word_aliases["last"], ("q", 3))
            self.assertEqual(sum(map(len, a.coalesced_words.values())), 9)

    def test_repacked_pairs_require_both_extracts_in_order(self):
        for order in ((1, 0, 2, 3), (1, 2, 2, 3), (1, 1, 2, 3)):
            a = allocate(repacked(order))
            self.assertNotIn("lo", a.word_aliases)
            self.assertEqual(a.word_aliases["hi"], ("q", 2))
        fixed = allocate(repacked(), pins={"q": 0, "lo": 6})
        self.assertNotIn("lo", fixed.word_aliases)
        self.assertEqual(fixed.word_aliases["hi"], ("q", 2))
        for site in ("s0", "lo"):
            image = compile_kernel(retain_sites(repacked(), {site}))
            self.assertEqual(image.ids.count(site), 1 if site == "s0" else 2)
            self.assertNotIn("lo", image.allocation.word_aliases)

    def test_pinned_subpair_proof_survives_an_unrelated_split(self):
        k = repacked(pressure=True)
        for remat, child in product((False, True), ("s3", "last")):
            a = allocate(k, pins={"q": 0, "hi": 2, child: 3}, max_regs=4,
                         spill=True, rematerialize=remat)
            self.assertEqual(a.spills, {} if remat else {"seed": -4})
            self.assertEqual(a.word_aliases["hi"], ("q", 2))
            self.assertEqual(a.word_aliases[child], ("q", 3))

    def test_tight_pack_and_extract(self):
        for width in (2, 4):
            kernel = packed(width)
            image = compile_kernel(kernel, max_regs=width, spill=True)
            a = image.allocation
            self.assertIs(a.kernel, kernel)
            self.assertEqual(a.pressure["R"], width)
            self.assertEqual(a.coalesced_words["pack"], tuple(range(width)))
            self.assertEqual(len(a.word_aliases), width * 2)
            self.assertFalse(a.spills)
            self.assertNotIn("pack", image.ids)
            for i in range(width):
                self.assertEqual(a.bindings[f"s{i}"], i)
                self.assertEqual(a.bindings[f"x{i}"], i)
                self.assertEqual(a.word_aliases[f"x{i}"], ("tuple", i))
                self.assertNotIn(f"x{i}", image.ids)

    def test_pin_translated_to_tuple_base(self):
        kernel = packed(4)
        a = allocate(kernel, pins={"x3": 11}, reserved={"R": (0, 1, 4)})
        self.assertEqual(a.bindings["tuple"], 8)
        self.assertEqual(a.bindings["s2"], 10)
        self.assertEqual(a.bindings["x3"], 11)

    def test_coalescing_after_pressure_relief(self):
        kernel = packed(4)
        # A fifth live word prevents a complete grouping on the first
        # attempt. Its removal alone is sufficient for an in-place PACK.
        ops = (Inst("seed", "MOV32I $0,9", ("seed",), remat=True),
               *kernel.instructions[:-1], Inst("use", "MOV RZ,$0", uses=("seed",)),
               kernel.instructions[-1])
        kernel = replace(kernel, regs=dict(kernel.regs, seed=Reg()), blocks=(Block("entry", ops),))
        pins = (None, {"s1": 1, "tuple": 0}, {"x2": 2, "tuple": 0}, {"s0": 0, "x0": 0})
        for remat, fixed in product((False, True), pins):
            image = compile_kernel(kernel, pins=fixed, max_regs=4, rematerialize=remat, spill=True)
            a = image.allocation
            self.assertEqual(a.rematerialized, ("seed",) if remat else ())
            self.assertEqual(a.spills, {} if remat else {"seed": -4})
            self.assertEqual(a.coalesced_words["pack"], (0, 1, 2, 3))
            self.assertEqual(a.usage["R"], 4)

    def test_partial_and_repeated_inputs(self):
        image = compile_kernel(packed(4), pins={"tuple": 8, "s1": 0})
        self.assertEqual(image.allocation.coalesced_words["pack"], (0, 2, 3))
        self.assertEqual(image.ids.count("pack"), 1)
        self.assertIn("MOV R9, R0;", image.sass)
        repeated = compile_kernel(packed(4, repeated=True), pins={"tuple": 0, "s0": 3})
        self.assertEqual(repeated.allocation.coalesced_words["pack"], (3,))
        self.assertEqual(repeated.ids.count("pack"), 3)
        for lane in range(3):
            self.assertIn(f"MOV R{lane}, R3;", repeated.sass)

    def test_repeated_extraction_pins_under_pressure(self):
        # Both names read word 1 and remain live after the second extract.
        # The tuple itself has no pin. One unrelated word must spill.
        regs = {"seed": Reg(), "tuple": Reg("R", 2), "x0": Reg(), "x1": Reg()}
        extracts = tuple(Inst(x, "MOV $0, ${1:1}", (x,), ("tuple",),
                              word_copies=((0, 0, 0, 1),)) for x in ("x0", "x1"))
        ops = (Inst("seed", "MOV32I $0,9", ("seed",)),
               Inst("pair", "MOV32I ${0:0},3; MOV32I ${0:1},7", ("tuple",)),
               *extracts, Inst("sum", "IADD RZ,PT,$0,$1", uses=("x0", "x1")),
               Inst("read", "MOV RZ,$0", uses=("seed",)), Inst("exit", "EXIT", effect="branch"))
        k = Kernel("extract", (), regs, (Block("entry", ops),))
        image = compile_kernel(k, max_regs=2, pins={"x0": 1, "x1": 1}, spill=True)
        a = image.allocation
        self.assertEqual(a.spills, {"seed": -4})
        self.assertEqual(a.word_aliases["x0"], ("tuple", 1))
        self.assertEqual(a.word_aliases["x1"], ("tuple", 1))

    def test_crossed_or_overwritten_inputs_are_unsafe(self):
        kernel = packed(2)
        bad = {"s0": 1, "s1": 0, "tuple": 0}
        with self.assertRaises(LiveConflict):
            allocate(kernel, pins=bad)
        with self.assertRaisesRegex(ValueError, "overwrites R0"):
            render(kernel, dict(bad, x0=0, x1=1))
        ops = list(kernel.instructions)
        ops.insert(3, Inst("clobber", "MOV32I $0,0", ("s0",)))
        modified = replace(kernel, blocks=(Block("entry", tuple(ops)),))
        a = allocate(modified)
        self.assertNotIn("s0", a.word_aliases)
        self.assertNotEqual(a.bindings["s0"], a.bindings["tuple"])

    def test_extended_group_can_fall_back_without_spilling(self):
        kernel = packed(2)
        ops = list(kernel.instructions)
        ops.insert(1, Inst("tmp", "MOV32I $0,1", ("tmp",)))
        kernel = replace(kernel, regs=dict(kernel.regs, tmp=Reg()),
                         blocks=(Block("entry", tuple(ops)),))
        # If s0 occupies word 0 of the tuple at R4, its second word would
        # overlap this independent earlier temporary. Plain MOVs are legal.
        image = compile_kernel(kernel, pins={"s0": 4, "tmp": 5}, max_regs=6, spill=True)
        self.assertFalse(image.allocation.spills)
        self.assertFalse(image.allocation.word_aliases)
        self.assertEqual(image.ids.count("pack"), 2)

    def test_retained_sites_keep_all_parts(self):
        kernel = packed(4)
        sites = {i.id for i in kernel.instructions if i.word_copies}
        pinned = compile_kernel(retain_sites(kernel, sites))
        self.assertEqual(pinned.ids.count("pack"), 4)
        self.assertFalse(pinned.allocation.word_aliases)
        self.assertFalse(pinned.allocation.coalesced_words)

    def test_malformed_metadata_cannot_erase_code(self):
        kernel = packed(2)
        for invalid in ({"early": False}, {"effect": "inline"},
                        {"text": "MOV ${0:0}, $2; MOV ${0:1}, $1"},
                        {"word_copies": ((0, 0, 0, 0), (0, 2, 1, 0))}):
            ops = tuple(replace(i, **invalid) if i.id == "pack" else i for i in kernel.instructions)
            with self.subTest(invalid=invalid), self.assertRaisesRegex(AllocationError, "word-copy"):
                allocate(replace(kernel, blocks=(Block("entry", ops),)))


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == os.environ.get("SASSLLVM_STRESS") == "1",
                     "requires sass-llc and sm_120")
class WordCopiesGPU(unittest.TestCase):
    def test_all_pair_selections_from_a_quadruple(self):
        from test_codegen_gpu import TID, launch, pack as pack_bytes

        words = [i * 0x010203 for i in range(256)]
        data = pack_bytes("I", words)
        for lo, hi in product(range(4), repeat=2):
            source = TID + f"""
            define void @pair(ptr %out, ptr %in) {{
              %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
              %i = zext i32 %t to i64
              %src = getelementptr <4 x i32>, ptr %in, i64 %i
              %dst = getelementptr <2 x i32>, ptr %out, i64 %i
              %x = load <4 x i32>, ptr %src, align 16
              %a = extractelement <4 x i32> %x, i32 {lo}
              %b = extractelement <4 x i32> %x, i32 {hi}
              %u = insertelement <2 x i32> poison, i32 %a, i32 0
              %v = insertelement <2 x i32> %u, i32 %b, i32 1
              store <2 x i32> %v, ptr %dst, align 8
              ret void
            }}
            """
            image = compile_kernel(select_ir(source))
            a = image.allocation
            shared = any(a.kernel.regs[v].width == 2 for v in a.word_aliases)
            self.assertEqual(shared, (lo, hi) in ((0, 1), (2, 3)))
            expected = pack_bytes("I", [words[4*t+k] for t in range(64) for k in (lo, hi)])
            self.assertEqual(launch(image, [bytes(len(expected)), data], block=64), [expected, data])

    def test_tight_vector_windows(self):
        from test_codegen_gpu import launch, pack as pack_bytes
        from test_vector import vector_float
        from sassllvm.ordering import order

        for width, contract in product((2, 4), ("", "contract")):
            kernel = select_ir(vector_float(width, contract))
            ordered = order(kernel)
            xs = [(t % 41 - 20) * 0.125 for t in range(128 * width)]
            ys = [(t % 23 - 11) * 0.25 for t in range(128 * width)]
            reference = pack_bytes("f", [x - x*y for x, y in zip(xs, ys)])
            args = [bytes(len(reference)), pack_bytes("f", xs), pack_bytes("f", ys)]
            for mode, reorder, n in product(("default", "tuned"), (False, True),
                                            range(width + 2, 17)):
                with self.subTest(width=width, contract=contract, mode=mode, reorder=reorder, n=n):
                    image = compile_kernel(ordered if reorder else kernel, schedule_mode=mode,
                                           max_regs=n, rematerialize=True, spill=True)
                    self.assertLessEqual(image.allocation.usage["R"], n)
                    self.assertEqual(launch(image, args, block=128), [reference, *args[1:]])

    def test_all_four_word_permutations_and_broadcast(self):
        from test_codegen_gpu import TID, launch, pack as pack_bytes

        source = TID + """
        define void @shuffle(ptr %out, ptr %in) {
          %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
          %i = zext i32 %t to i64
          %src = getelementptr <4 x i32>, ptr %in, i64 %i
          %dst = getelementptr <4 x i32>, ptr %out, i64 %i
          %x = load <4 x i32>, ptr %src, align 16
          %v = shufflevector <4 x i32> %x, <4 x i32> poison, <4 x i32> <ORDER>
          store <4 x i32> %v, ptr %dst, align 16
          ret void
        }"""
        words = [i * 0x010203 & 0xffffffff for i in range(256)]
        data = pack_bytes("I", words)
        masks = list(permutations(range(4))) + [(k,) * 4 for k in range(4)]
        for mask in masks:
            with self.subTest(mask=mask):
                order = ", ".join(f"i32 {i}" for i in mask)
                selected = select_ir(source.replace("ORDER", order))
                image = compile_kernel(selected)
                reference = pack_bytes("I", [words[4*t + k] for t in range(64) for k in mask])
                result = launch(image, [bytes(len(data)), data], block=64)
                self.assertEqual(result, [reference, data])
