"""Cross-edge PACK operands and last-use overwrites of aligned vectors."""

from dataclasses import replace
from itertools import product
import unittest

from sassllvm.allocation import RegisterPressureError, allocate
from sassllvm.compiler import select_ir
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import order
from sassllvm.pipeline import compile_kernel, retain_sites
from test_allocation_words import pack
from test_codegen_gpu import GPU, TID, launch, pack as pack_bytes


def transform(width, *, crossing=False):
    regs = {"src": Reg("R", width), "tuple": Reg("R", width)}
    seed = "; ".join(f"MOV32I ${{0:{i}}},{i + 1}" for i in range(width))
    head = [Inst("src", seed, ("src",))]
    inputs = []
    for i in range(width):
        old, new = f"x{i}", f"y{i}"
        regs[old] = regs[new] = Reg()
        head.extend((
            Inst(old, f"MOV $0,${{1:{i}}}", (old,), ("src",), word_copies=((0, 0, 0, i),)),
            Inst(new, "IADD $0,PT,$1,7", (new,), (old,)),
        ))
        inputs.append(new)
    tail = (pack(inputs), Inst("read", "MOV RZ,${0:0}", uses=("tuple",)),
            Inst("exit", "EXIT", effect="branch"))
    if crossing:
        blocks = (Block("head", tuple(head), ("store",)), Block("store", tail))
    else:
        blocks = (Block("head", (*head, *tail)),)
    return Kernel("map_words", (), regs, blocks)


class PackStorage(unittest.TestCase):
    def test_reuse_input_storage_only_if_ordinary_coloring_fails(self):
        for width, crossing in product((2, 4), (False, True)):
            with self.subTest(width=width, crossing=crossing):
                k = transform(width, crossing=crossing)
                roomy = allocate(k, max_regs=2 * width)
                self.assertNotEqual(roomy.bindings["src"], roomy.bindings["tuple"])
                self.assertEqual(roomy.coalesced_words["pack"], tuple(range(width)))
                image = compile_kernel(k, max_regs=width, spill=True)
                a = image.allocation
                self.assertEqual(a.word_aliases["tuple"], ("src", 0))
                self.assertNotIn("tuple", a.copy_aliases)
                self.assertEqual(a.pressure["R"], width)
                self.assertFalse(a.spills)
                self.assertNotIn("pack", image.ids)
                for i in range(width):
                    self.assertEqual(a.word_aliases[f"x{i}"], ("src", i))
                    self.assertEqual(a.word_aliases[f"y{i}"], ("src", i))

    def test_reject_live_old_word_early_write_or_locked_mapping(self):
        k = transform(2)
        src = k.instructions

        def edited(*ops):
            return replace(k, blocks=(Block("head", ops),))

        tests = (
            edited(*src[:3], Inst("later", "MOV RZ,$0", uses=("x0",)), *src[3:]),
            edited(*src[:3], Inst("later", "MOV RZ,${0:0}", uses=("src",)), *src[3:]),
            edited(*src[:2], replace(src[2], early=True), *src[3:]),
            edited(*src[:-3], pack(("y1", "y0")), *src[-2:]),
            retain_sites(k, {"x0"}),
            retain_sites(k, {"pack"}),
        )
        for index, modified in enumerate(tests):
            with self.subTest(case=index), self.assertRaises(RegisterPressureError):
                allocate(modified, max_regs=2)
        for name in ("src", "tuple", "x0", "y0"):
            with self.subTest(pin=name), self.assertRaises(RegisterPressureError):
                allocate(k, pins={name: 0}, max_regs=2)

    def test_edge_requires_unique_predecessor_and_use(self):
        k = transform(2, crossing=True)
        head, store = k.blocks
        self.assertIn("y0", allocate(k).word_aliases)
        bypass = replace(k, blocks=(replace(head, successors=("store", "other")),
                                    Block("other", (), ("store",)), store))
        self.assertNotIn("y0", allocate(bypass).word_aliases)
        extra = Inst("observe", "MOV RZ,$0", uses=("y0",))
        head = replace(head, instructions=(*head.instructions, extra))
        self.assertNotIn("y0", allocate(replace(k, blocks=(head, store))).word_aliases)

    @GPU
    def test_merged_scalar_memory_operations(self):
        for width, crossing, mode in product((2, 4), (False, True), ("default", "tuned")):
            with self.subTest(width=width, crossing=crossing, mode=mode):
                k = order(select_ir(memory_map(width, crossing)))
                image = compile_kernel(k, max_regs=5 if width == 2 else 6, schedule_mode=mode)
                suffix = str(width * 32)
                self.assertIn(f"LDG.E.{suffix} ", image.sass)
                self.assertIn(f"STG.E.{suffix} ", image.sass)
                self.assertNotIn("MOV ", image.sass)
                self.assertEqual(image.allocation.frame_size, 0)
                values = [(i * 0x8216EF97) & 0xffffffff for i in range(width * 128)]
                expected = [(v + i % width + 7) & 0xffffffff
                            if not crossing or i < 64 * width else 0
                            for i, v in enumerate(values)]
                data = pack_bytes("I", values)
                actual = launch(image, [bytes(len(data)), data], block=128)
                self.assertEqual(actual, [pack_bytes("I", expected), data])


def memory_map(width, crossing):
    lines = [TID, "define void @map_words(ptr align 16 %dst, ptr align 16 %src) {",
             "%t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()",
             "%i = zext i32 %t to i64", f"%base = mul i64 %i, {width}",
             "%x = getelementptr i32, ptr %src, i64 %base",
             "%y = getelementptr i32, ptr %dst, i64 %base"]
    for i in range(width):
        lines.extend((f"%p{i} = getelementptr i32, ptr %x, i64 {i}",
                      f"%a{i} = load i32, ptr %p{i}, align 4",
                      f"%b{i} = add i32 %a{i}, {i + 7}"))
    if crossing:
        lines.extend(("%enabled = icmp ult i32 %t, 64",
                      "br i1 %enabled, label %write, label %done", "write:"))
    for i in range(width):
        lines.extend((f"%d{i} = getelementptr i32, ptr %y, i64 {i}",
                      f"store i32 %b{i}, ptr %d{i}, align 4"))
    if crossing:
        lines.extend(("br label %done", "done:"))
    return "\n".join((*lines, "ret void", "}"))
