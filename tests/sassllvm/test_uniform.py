"""Selection of immutable parameter loads into uniform registers."""

from dataclasses import replace
from itertools import product
import os
import random
import unittest

from assembler import CudaModule
from sassllvm.allocation import RegisterPressureError
from sassllvm.compiler import select_ir
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.ordering import order
from sassllvm.pipeline import compile_kernel
from sassllvm.uniform import select_uniforms
from test_codegen_gpu import EXAMPLES, GPU, TID, launch, pack


def scalar(operands=("x", "a")):
    load = Inst("arg", "LDC $0, #param(a)", ("a",), remat=True, origin="LDC line 1")
    index = Inst("tid", "S2R $0, SR_TID.X", ("x",), origin="S2R", remat=True)
    add = Inst("add", "IADD $0, PT, $1, $2", ("y",), operands, origin="IADD",
               alternatives=("IMAD $0, $1, 0x1, $2", "IADD3 $0, $1, $2, RZ"))
    exit = Inst("exit", "EXIT", effect="branch")
    return Kernel("test", (("a", 4),), {v: Reg() for v in "axy"},
                  (Block("entry", (load, index, add, exit)),), aliases=(("a", "input"),))


def with_ops(kernel, *ops):
    return replace(kernel, blocks=(Block("entry", ops),))


def map_arg(ty="i32", body="%r = add i32 %x, %arg", result=None, decls="", extend="zext"):
    result = result or ty
    return f"""
    {TID}
    {decls}
    define void @test(ptr %out, ptr %data, {ty} %arg) {{
      %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %i = {extend} i32 %tid to i64
      %p = getelementptr {ty}, ptr %data, i64 %i
      %q = getelementptr {result}, ptr %out, i64 %i
      %x = load {ty}, ptr %p
      {body}
      store {result} %r, ptr %q
      ret void
    }}
    """


def loaded(kernel, parameter):
    return next(i.defs[0] for i in kernel.instructions if f"#param({parameter})" in i.text)


class UniformSelection(unittest.TestCase):
    def test_scalar_keeps_names_and_only_legal_choices(self):
        for operands in (("x", "a"), ("a", "x")):
            k = scalar(operands)
            u = select_uniforms(k)
            self.assertIs(select_uniforms(u), u)
            self.assertEqual(u.regs, dict(k.regs, a=Reg("UR")))
            self.assertEqual(k.regs["a"], Reg())
            self.assertEqual(u.aliases, k.aliases)
            self.assertEqual([i.id for i in k.instructions], [i.id for i in u.instructions])
            arg, tid, add, exit = u.instructions
            self.assertEqual(arg.text, "LDCU $0, #param(a)")
            self.assertEqual(add.uses, ("x", "a"))
            self.assertEqual(add.alternatives, ("IADD3 $0, $1, $2, RZ",))
            for choice in (add.text,) + add.alternatives:
                image = compile_kernel(with_ops(u, arg, tid, replace(add, text=choice), exit))
                self.assertIn(("UGPR", image.allocation.bindings["a"]),
                              image.machine.instructions[image.ids.index("add")].reads)

    def test_original_and_agent_constraints(self):
        k = scalar()
        pinned = replace(k, pins=(("a", 6),))
        self.assertIs(select_uniforms(pinned), pinned)
        with self.assertRaisesRegex(ValueError, "conflicts with LLVM binding"):
            select_uniforms(pinned, pins={"a": 8})
        for options in (dict(pins={"a": 4}), dict(locked={"arg"}), dict(locked={"add"}),
                        dict(required_reuse={("add", 0): "Rb"}),
                        dict(reserved={"UR": tuple(range(80))})):
            self.assertIs(select_uniforms(k, **options), k)
        k = replace(k, reserved=(("UR", 1),))
        u = select_uniforms(k, reserved={"UR": (0,)})
        self.assertEqual(u.reserved, k.reserved)
        self.assertEqual(compile_kernel(u, reserved={"UR": (0,)}).allocation.bindings["a"], 2)

    def test_reject_non_parameter_or_narrow_load(self):
        k = scalar()
        arg, *others = k.instructions
        for change in (dict(text="LDC.U8 $0, #param(a)", origin="LDC8"),
                       dict(text="LDC.U16 $0, #param(a)", origin="LDC16"),
                       dict(text="LDC $0, c[0x0][0x360]", origin="S2R"),
                       dict(text="LDC $0, #param(missing)"), dict(origin="INLINEASM"),
                       dict(remat=False), dict(effect="inline")):
            test = with_ops(k, replace(arg, **change), *others)
            self.assertIs(select_uniforms(test), test)
        for change in (dict(params=(("a", 1),)), dict(params=(("a", 2),)),
                       dict(regs=dict(k.regs, a=Reg("P")))):
            test = replace(k, **change)
            self.assertIs(select_uniforms(test), test)

    def test_rollback_all_uses_on_unsupported_operand(self):
        k = scalar()
        arg, tid, add, exit = k.instructions
        for extra in (replace(add, id="second", effect="inline"),
                      replace(add, id="second", ties=((0, 1),)),
                      replace(add, id="second", origin="FSUB", text="FADD $0, $2, -$1",
                              alternatives=()),
                      replace(add, id="second", text="IADD $0, PT, $1, RZ", alternatives=()),
                      Inst("copy", "MOV $0, $1", ("x",), ("a",), copy=True),
                      replace(arg, id="again")):
            test = with_ops(k, arg, tid, add, extra, exit)
            self.assertIs(select_uniforms(test), test)
        inline = select_ir((EXAMPLES / "inline.ll").read_bytes())
        self.assertIs(select_uniforms(inline), inline)

    def test_only_before_first_branch_and_outside_loops(self):
        k = scalar()
        arg, tid, add, exit = k.instructions
        for test in (with_ops(k, tid, add, arg, exit),
                     with_ops(k, arg, tid, exit, add),
                     replace(k, blocks=(Block("entry", (arg, tid), ("body",)),
                                        Block("body", (add, exit)))),
                     replace(k, blocks=(Block("loop", k.instructions, ("loop",)),))):
            self.assertIs(select_uniforms(test), test)
        guarded = select_ir((EXAMPLES / "vadd.ll").read_bytes())
        u = select_uniforms(guarded)
        self.assertEqual(u.blocks[1:], guarded.blocks[1:])
        self.assertEqual([u.regs[loaded(u, f"arg{i}")].file for i in range(4)],
                         ["R", "R", "R", "UR"])

    def test_single_uniform_slot_with_two_candidate_parameters(self):
        k = scalar()
        arg, tid, add, exit = k.instructions
        second = replace(arg, id="arg2", text="LDC $0, #param(x)", defs=("x",))
        k = with_ops(replace(k, params=(("a", 4), ("x", 4))), arg, second, add, exit)
        u = select_uniforms(k)
        self.assertEqual(sum(reg.file == "UR" for reg in u.regs.values()), 1)
        self.assertIs(select_uniforms(u), u)
        compile_kernel(u)

    def test_shared_stride_and_pressure(self):
        k = select_ir(map_arg())
        u = select_uniforms(k)
        self.assertIs(select_uniforms(u), u)
        self.assertEqual(len(u.instructions), len(k.instructions) + 1)
        stride, = [i for i in u.instructions if i.literal == 4]
        self.assertTrue(stride.remat)
        wide = [i for i in u.instructions if i.text.startswith("IMAD.WIDE")]
        self.assertEqual(len(wide), 2)
        for inst in wide:
            self.assertEqual(inst.uses[-1], stride.defs[0])
            self.assertEqual(u.regs[inst.uses[1]], Reg("UR", 2))
        with self.assertRaises(RegisterPressureError):
            compile_kernel(order(k), max_regs=4)
        image = compile_kernel(order(u), max_regs=4)
        self.assertFalse(image.allocation.spills)
        self.assertEqual(image.allocation.pressure["R"], 4)
        self.assertLess(image.allocation.banks.conflicts,
                        compile_kernel(order(k)).allocation.banks.conflicts)

    def test_reserve_aligned_pairs_before_promoting_scalars(self):
        k = select_ir(map_arg())
        pinned = loaded(k, "arg1")
        k = replace(k, pins=((pinned, 8), ("desc", 2)),
                    reserved=tuple(("UR", n) for n in range(6, 80)))
        reserved = {"UR": (4,)}
        u = select_uniforms(k, reserved=reserved)
        self.assertEqual(u.regs[pinned], Reg("R", 2))
        self.assertEqual(u.regs[loaded(u, "arg0")], Reg("UR", 2))
        self.assertEqual(u.regs[loaded(u, "arg2")], Reg("UR"))
        bindings = compile_kernel(u, reserved=reserved).allocation.bindings
        self.assertEqual(bindings[loaded(u, "arg0")], 0)
        self.assertEqual(bindings[loaded(u, "arg2")], 5)
        self.assertEqual(bindings[pinned], 8)
        # Two free words in distinct rows cannot form an aligned pair.
        u = select_uniforms(k, reserved={"UR": (1, 4)})
        self.assertEqual(u.regs[loaded(u, "arg0")], Reg("R", 2))
        self.assertFalse(any(i.literal == 4 for i in u.instructions))

    def test_failed_wide_candidate_leaves_no_stride(self):
        k = select_ir(map_arg())
        ops = list(k.instructions)
        for n in range(2):
            ops.insert(-1, Inst(f"protect{n}", "NOP", uses=(loaded(k, f"arg{n}"),),
                                effect="inline"))
        k = with_ops(k, *ops)
        u = select_uniforms(k)
        self.assertEqual(set(u.regs), set(k.regs))
        self.assertEqual(len(u.instructions), len(k.instructions))
        self.assertEqual(u.regs[loaded(u, "arg2")], Reg("UR"))

    def test_existing_scalar_can_use_an_unpaired_uniform_word(self):
        k = select_ir(map_arg())
        k = replace(k, regs=dict(k.regs, existing=Reg("UR")), pins=(("desc", 2),))
        with self.assertRaisesRegex(ValueError, "invalid pin"):
            select_uniforms(k, pins={"existing": "UR5"})
        reserved = {"UR": (4, *range(6, 80))}
        u = select_uniforms(k, reserved=reserved)
        self.assertEqual(u.regs[loaded(u, "arg0")], Reg("UR", 2))
        self.assertEqual(u.regs[loaded(u, "arg1")], Reg("R", 2))
        self.assertEqual(u.regs[loaded(u, "arg2")], Reg())
        compile_kernel(u, reserved=reserved)

    def test_different_stride_values_and_existing_names(self):
        k = select_ir(map_arg("i64", "%r = trunc i64 %x to i32", result="i32"))
        # The unused scalar might be optimized away, leaving two pointers.
        k = replace(k, regs=dict(k.regs, **{"uniform.stride.4": Reg()}))
        u = select_uniforms(k)
        strides = {i.literal: i.defs[0] for i in u.instructions if i.literal is not None}
        self.assertEqual(set(strides), {4, 8})
        self.assertNotEqual(strides[4], "uniform.stride.4")
        compile_kernel(u)


@GPU
class UniformGPU(unittest.TestCase):
    def test_changing_arguments_and_pointer_pairs(self):
        count = 128
        size = count * 4
        for mode, extension in product(("default", "tuned"), ("sext", "zext")):
            selected = select_uniforms(select_ir(map_arg(extend=extension)))
            image = compile_kernel(order(selected), schedule_mode=mode)
            module = CudaModule(image.cubin)
            buffers = [module.devmem_alloc(size) for _ in range(4)]
            try:
                for n in range(16):
                    inp, out = buffers[n % 2], buffers[2 + n % 2]
                    values = [(i * 0x1001001 + n) & 0xffffffff for i in range(count)]
                    scalar = (n * 0x1234567 + 0xf0000000) & 0xffffffff
                    module.device_write(inp, pack("I", values))
                    module.device_write(out, b"\x55" * size)
                    module.launch("test", grid=(1,), block=(count,), args=[out, inp, scalar])
                    module.synchronize()
                    expected = pack("I", [(v + scalar) & 0xffffffff for v in values])
                    self.assertEqual(bytes(module.device_read(out, size)), expected)
            finally:
                for buf in buffers:
                    module.devmem_free(buf)

    def test_guarded_grid(self):
        k = select_uniforms(select_ir((EXAMPLES / "vadd.ll").read_bytes()))
        image = compile_kernel(order(k), schedule_mode="tuned")
        x, y = pack("f", list(range(128))), pack("f", [3.5] * 128)
        for n in (0, 1, 33, 127, 128):
            actual, _, _ = launch(image, [bytes(512), x, y, n], block=64, grid=2)
            self.assertEqual(actual, pack("f", [i + 3.5 if i < n else 0 for i in range(128)]))

    def test_fp64_and_i64(self):
        for ty, fmt, op, scalar, expected in (
            ("double", "d", "fmul", int.from_bytes(pack("d", [-2.5]), "little"), lambda x: -2.5*x),
            ("i64", "Q", "sub", 0x123456789abcdef0, lambda x: (x - 0x123456789abcdef0) % (1 << 64)),
        ):
            k = select_uniforms(select_ir(map_arg(ty, f"%r = {op} {ty} %x, %arg")))
            self.assertEqual(k.regs[loaded(k, "arg2")], Reg("UR", 2))
            values = [i * 0x100003 for i in range(64)]
            image = compile_kernel(order(k), schedule_mode="tuned")
            actual, _ = launch(image, [bytes(512), pack(fmt, values), scalar], block=64)
            self.assertEqual(actual, pack(fmt, list(map(expected, values))))

    @unittest.skipUnless(os.environ.get("SASSLLVM_STRESS") == "1", "extended differential matrix")
    def test_arithmetic_matrix(self):
        rng = random.Random(120)
        for ty, fmt in (("i32", "I"), ("i64", "Q"), ("float", "f"), ("double", "d")):
            size = 8 if fmt in ("Q", "d") else 4
            integer = ty.startswith("i")
            ops = ["add", "sub", "and", "or", "xor"] if integer else ["fadd", "fsub", "fmul"]
            if ty == "i32":
                ops.extend(("mul", "shl", "ashr", "lshr"))
            cases = [(f"%r = {op} {ty} %x, %arg", None, "") for op in ops]
            pred = "icmp ult" if integer else "fcmp olt"
            cases.append((f"%p0 = {pred} {ty} %x, %arg\n %r = select i1 %p0, i32 3, i32 7", "i32", ""))
            if not integer:
                fma = f"llvm.fma.f{size*8}"
                decl = f"declare {ty} @{fma}({ty}, {ty}, {ty})"
                for b, c in (("%x", "%arg"), ("%arg", "%x")):
                    cases.append((f"%r = call {ty} @{fma}({ty} %x, {ty} {b}, {ty} {c})", None, decl))
            elif ty == "i32":
                for a, b, c in (("%arg", "%x", "%x"), ("%x", "%arg", "%x"), ("%x", "%x", "%arg")):
                    cases.append((f"%y = mul i32 {a}, {b}\n %r = add i32 %y, {c}", None, ""))
            for body, result, decl in cases:
                original = select_ir(map_arg(ty, body, result, decl))
                u = select_uniforms(original)
                self.assertEqual(u.regs[loaded(u, "arg2")].file, "UR", body)
                data = rng.randbytes(128 * size)
                scalar = 11 if integer else int.from_bytes(pack(fmt, [-3.125]), "little")
                args = [bytes(128 * (4 if result else size)), data, scalar]
                expected = launch(compile_kernel(original), args, block=128)
                for mode, strategy in product(("default", "tuned"), ("source", "default", "pressure", "reuse")):
                    with self.subTest(ty=ty, body=body, mode=mode, strategy=strategy):
                        image = compile_kernel(order(u, strategy=strategy), schedule_mode=mode)
                        self.assertEqual(launch(image, args, block=128), expected)
