"""Operand sign/absolute folding through chains, including -0 and NaNs."""
import struct
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import GPU, launch, map_ir, pack
from test_floatops import FORMATS, FTZ, inputs


def modified(ty, op, *, pin=False, ftz=False):
    suffix = FORMATS[ty][0]
    decl = (f"declare {ty} @llvm.fabs.{suffix}({ty})\n"
            f"declare {ty} @llvm.fma.{suffix}({ty}, {ty}, {ty})")

    def bind(n):
        return f", !sass.bind !{n}" if pin else ""

    setup = f"""
      %n = fneg {ty} %x
      %abs = call {ty} @llvm.fabs.{suffix}({ty} %n){bind(0)}
      %a = fneg {ty} %abs{bind(1)}
      %b = fneg {ty} %y{bind(2)}
    """
    if op in ("fma", "immb", "immc"):
        b = "2.0" if op == "immb" else "%b"
        c = "2.0" if op == "immc" else "%abs"
        use = f"%r = call {ty} @llvm.fma.{suffix}({ty} %a, {ty} {b}, {ty} {c})"
    elif op == "cmp":
        use = f"%p = fcmp ult {ty} %a, %b\n %r = select i1 %p, {ty} %x, {ty} %y"
    else:
        use = f"%r = {op} {ty} %a, %b"
    ir = map_ir(ty, setup + use, decls=decl)
    if pin:
        ir += '!0 = !{!"R20"}\n!1 = !{!"R22"}\n!2 = !{!"R24"}\n'
    if ftz:
        ir = ir.replace("ptr %ys) {", "ptr %ys) " + FTZ + " {")
    return ir


class OperandModifiers(unittest.TestCase):
    def test_composition(self):
        for ty in ("float", "double"):
            with self.subTest(ty=ty):
                k = select_ir(modified(ty, "fma"))
                text = [i.text for i in k.instructions]
                op = "FFMA" if ty == "float" else "DFMA"
                self.assertIn(op + " $0, -|$1|, -$2, |$3|", text)
                self.assertFalse(any(t.startswith("LOP3") for t in text))
                sub = select_ir(modified(ty, "fsub"))
                add = "FADD" if ty == "float" else "DADD"
                self.assertIn(add + " $0, -|$1|, $2", [i.text for i in sub.instructions])
                pinned = select_ir(modified(ty, "fma", pin=True))
                self.assertEqual(set(dict(pinned.pins).values()), {20, 22, 24})
                self.assertIn(op + " $0, $1, $2, $3", [i.text for i in pinned.instructions])

    def test_materialize_escaping_sign(self):
        ir = modified("float", "fmul").replace(
            "%r = fmul", "store volatile float %a, ptr %ys\n %r = fmul")
        k = select_ir(ir)
        origins = [i.origin for i in k.instructions]
        self.assertIn("FABS", origins)
        self.assertEqual(origins.count("FNEG"), 2)
        self.assertIn("FMUL $0, -|$1|, -$2", [i.text for i in k.instructions])

    @GPU
    def test_output_sign_is_exact(self):
        for ty in ("float", "double"):
            suffix, fmt, _, _ = FORMATS[ty]
            xs, ys = inputs(ty)
            sign = 1 << (8*struct.calcsize(fmt)-1)
            for op, want in (("neg", [x ^ sign for x in xs]),
                             ("abs", [x & ~sign for x in xs])):
                fn = "llvm.fabs." + suffix
                body = f"%r = fneg {ty} %x" if op == "neg" else f"%r = call {ty} @{fn}({ty} %x)"
                ir = map_ir(ty, body, decls=f"declare {ty} @{fn}({ty})")
                data = pack(fmt, xs)
                out = launch(compile_ir(ir), [bytes(len(data)), data, pack(fmt, ys)],
                             block=len(xs))[0]
                self.assertEqual(out, pack(fmt, want))

    @GPU
    def test_bits_against_forced_materializations(self):
        for ty, ftz in (("double", False), ("float", True), ("float", False)):
            xs, ys = inputs(ty)
            fmt = FORMATS[ty][1]
            data = [pack(fmt, values) for values in (xs, ys)]
            args = [bytes(len(data[0])), *data]
            for op in ("fma", "immb", "immc", "fadd", "fsub", "fmul", "cmp"):
                with self.subTest(ty=ty, ftz=ftz, op=op):
                    baseline = compile_ir(modified(ty, op, ftz=ftz, pin=True))
                    image = compile_ir(modified(ty, op, ftz=ftz), schedule_mode="tuned")
                    ref = launch(baseline, args, block=len(xs))[0]
                    got = launch(image, args, block=len(xs))[0]
                    if ty == "float" or op == "cmp":
                        self.assertEqual(got, ref)
                        continue
                    # LLVM permits either sign on arithmetic NaN results.
                    # sm_120 FP64 applies operand modifiers to finite values
                    # but can propagate the original sign of a NaN. Require
                    # bit equality everywhere else, including the payload.
                    for (x,), (y,) in zip(struct.iter_unpack("<Q", got),
                                          struct.iter_unpack("<Q", ref), strict=True):
                        if x != y:
                            self.assertEqual(x ^ y, 1 << 63)
                            self.assertEqual(x & 0x7ff8000000000000, 0x7ff8000000000000)


if __name__ == "__main__":
    unittest.main()
