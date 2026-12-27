"""The scheduler may reuse an exact raw import within the current compile."""
import unittest
from unittest.mock import patch

import assembler
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel
from sassllvm.render import render
from test_allocation_banks import mov, three
from test_allocation_rewrite import pressure


class PhysicalImports(unittest.TestCase):
    def test_one_import_per_compile_and_independent_assembly(self):
        k = three(mov("a"), mov("b"), mov("a", "again"))
        with patch("assembler.import_sass", wraps=assembler.import_sass) as imports, \
                patch("assembler.assemble_kernel", wraps=assembler.assemble_kernel) as assemble:
            a = compile_kernel(k)
            b = compile_kernel(k)
        self.assertEqual(a.cubin, b.cubin)
        self.assertEqual(imports.call_count, 2)
        self.assertEqual(assemble.call_count, 2)
        for call in assemble.call_args_list:
            self.assertTrue(call.kwargs["strict_deps"])
        self.assertEqual(a.cubin, compile_kernel(k, bank_aware=False).cubin)

    def test_recolored_stream_reuses_the_matching_binding(self):
        k = three(Inst("add", "FADD RZ,$0,$1", uses=("a", "c")), mov("b"))
        with patch("assembler.import_sass", wraps=assembler.import_sass) as imports:
            image = compile_kernel(k, reuse=False)
        baseline, proposal = [call.args[0] for call in imports.call_args_list]
        self.assertNotEqual(baseline, proposal)
        pins = image.allocation.bindings
        self.assertEqual(proposal, render(k, pins)[0])
        fixed = compile_kernel(k, pins=pins, bank_aware=False, reuse=False)
        self.assertEqual(image.cubin, fixed.cubin)

    def test_frame_pragma_included_in_the_key(self):
        with patch("assembler.import_sass", wraps=assembler.import_sass) as imports:
            image = compile_kernel(pressure(), max_regs=2, spill=True)
        a = image.allocation
        self.assertGreater(a.frame_size, 0)
        call, = imports.call_args_list
        self.assertEqual(call.args[0], render(a.kernel, a.bindings, frame_size=a.frame_size)[0])

    def test_required_marks_trigger_an_annotated_import(self):
        k = three(mov("a"), mov("b"), mov("a", "again"))
        with patch("assembler.import_sass", wraps=assembler.import_sass) as imports:
            image = compile_kernel(k, required_reuse={("reada", 0): ("Rb",)}, reuse=False)
        pc = image.ids.index("reada")
        self.assertEqual(imports.call_args.kwargs["required_reuse"], {pc: ("Rb",)})
        self.assertIn("Rb", image.machine.instructions[pc].reuse_slots)

    def test_reimport_after_padding(self):
        regs = {v: Reg("R", width) for v, width in zip("abcd", (4, 2, 4, 4))}
        ops = (Inst("mma", "HMMA.16816.F32.BF16 $0,$1,$2,$3", ("d",), ("a", "b", "c"),
                    effect="inline"),
               Inst("use", "MOV RZ,${0:0}", uses=("d",)),
               Inst("exit", "EXIT", effect="branch"))
        k = Kernel("pad", (), regs, (Block("entry", ops),))
        with patch("assembler.import_sass", wraps=assembler.import_sass) as imports:
            image = compile_kernel(k)
        first, padded = [call.args[0] for call in imports.call_args_list]
        self.assertNotIn("NOP;", first)
        self.assertIn("NOP;", padded)
        self.assertTrue(image.padding)
        self.assertEqual(image.cubin, compile_kernel(k, bank_aware=False).cubin)
