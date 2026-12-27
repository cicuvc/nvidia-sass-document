"""All 128 matrix elements of a tensor-core operation on distinct lane fragments."""
import random
import struct
import unittest
from unittest.mock import patch

import assembler

from assembler.stall_solver import Gap, StallCapacityError, solve_stalls
from sassllvm import compile_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack

MMA = {
    "bf16": "HMMA.16816.F32.BF16 $0, $1, $2, $3",
    "f16": "HMMA.16816.F32.F16 $0, $1, $2, $3",
    "e4m3": "QMMA.16832.F32.E4M3.E4M3 $0, $1, $2, $3",
    "s8": "IMMA.16832.S8.S8 $0, $1.ROW, $2.COL, $3",
}


def inline(fmt):
    ir = (EXAMPLES / "tensor.ll").read_text().replace(MMA["bf16"], MMA[fmt])
    return ir.replace("float", "i32") if fmt == "s8" else ir


def native(fmt):
    """The ten scalar arguments of the LLVM intrinsic form three register groups."""
    src = (EXAMPLES / "mma.ll").read_text()
    if fmt == "bf16":
        return src
    name = "llvm.nvvm.mma.m16n8k16.row.col.bf16"
    if fmt == "f16":
        src = src.replace(name, "llvm.nvvm.mma.m16n8k16.row.col.f32.f32")
        src = src.replace("i32, " * 6, "<2 x half>, " * 6)
        casts = []
        for v in ["A0", "A1", "A2", "A3", "B0", "B1"]:
            casts.append(f"  %h{v} = bitcast i32 %{v} to <2 x half>")
            src = src.replace(f"i32 %{v},", f"<2 x half> %h{v},")
        return src.replace("  %ret =", "\n".join(casts) + "\n  %ret =")
    if fmt in ("s8", "u8", "u8.s8", "s8.u8"):
        return src.replace(name, f"llvm.nvvm.mma.m16n8k32.row.col.{fmt}").replace("float", "i32")
    if fmt in ("e4m3", "e5m2"):
        fmt += "." + fmt
    return src.replace(name, f"llvm.nvvm.mma.m16n8k32.row.col.f32.{fmt}.f32")


def encode(x, fmt):
    if fmt == "bf16":
        return struct.pack("<f", x)[2:]
    if fmt == "f16":
        return struct.pack("<e", x)
    if fmt == "e4m3":
        return bytes([(0x80 if x < 0 else 0) | [0, 0x38, 0x40, 0x44, 0x48][abs(x)]])
    if fmt == "e5m2":
        return bytes([(0x80 if x < 0 else 0) | [0, 0x3c, 0x40, 0x42, 0x44][abs(x)]])
    if fmt in ("s8", "u8"):
        return struct.pack("b" if fmt == "s8" else "B", x)
    raise ValueError(fmt)


def tile(fmt, seed):
    """Use small exact integers to test the matrix map independently of rounding."""
    rng = random.Random(seed)
    k = 16 if fmt in ("bf16", "f16") else 32
    packed = k // 8
    left, _, right = fmt.partition(".")
    right = right or left
    def sample(kind):
        return rng.randint(124, 132) if kind == "u8" else rng.randint(-4, 4)
    a = [[sample(left) for _ in range(k)] for _ in range(16)]
    b = [[sample(right) for _ in range(8)] for _ in range(k)]
    c = [[rng.randint(-12, 12) for _ in range(8)] for _ in range(16)]
    d = [[c[i][j] + sum(a[i][m] * b[m][j] for m in range(k))
          for j in range(8)] for i in range(16)]
    lhs, rhs = bytearray(), bytearray()
    acc, out = [], []
    for lane in range(32):
        group, thread = divmod(lane, 4)
        for word in range(4):
            row = group + 8*(word % 2)
            offset = packed*thread + (word//2)*(k//2)
            for j in range(packed):
                lhs.extend(encode(a[row][offset + j], left))
        for word in range(2):
            offset = packed*thread + word*(k//2)
            for j in range(packed):
                rhs.extend(encode(b[offset + j][group], right))
        for word in range(4):
            row, col = group + 8*(word//2), thread*2 + word % 2
            acc.append(c[row][col])
            out.append(d[row][col])
    code = "i" if left in ("u8", "s8") else "f"
    return bytes(lhs), bytes(rhs), pack(code, acc), pack(code, out)


class Tensor(unittest.TestCase):
    def test_stall_witness(self):
        with self.assertRaises(StallCapacityError) as failure:
            solve_stalls([1, 1], [Gap(0, 1, 28, "tensor result")], pc_base=42)
        self.assertEqual(failure.exception.path, (42, 43))
        self.assertEqual(failure.exception.deficit, 13)
        self.assertEqual(failure.exception.reason, "tensor result")

    def test_native_fragments(self):
        for fmt in MMA:
            with self.subTest(fmt=fmt):
                direct = compile_ir(native(fmt))
                self.assertEqual(direct.cubin, compile_ir(inline(fmt)).cubin)
                self.assertNotIn("MOV ", direct.sass)
                inst = next(i for i in direct.allocation.kernel.instructions if i.origin == "MMA")
                self.assertEqual([direct.allocation.kernel.regs[v].width for v in inst.defs + inst.uses],
                                 [4, 4, 2, 4])

    @GPU
    def test_native_tiles(self):
        for fmt in (*MMA, "e5m2", "e4m3.e5m2", "e5m2.e4m3", "u8", "u8.s8", "s8.u8"):
            a, b, c, d = [b"".join(data) for data in zip(*(tile(fmt, n) for n in range(4)))]
            with self.subTest(fmt=fmt):
                image = compile_ir(native(fmt), schedule_mode="tuned")
                self.assertEqual(launch(image, [bytes(len(d)), a, b, c], block=128),
                                 [d, a, b, c])

    @GPU
    def test_zero_accumulator(self):
        for fmt in MMA:
            ir = native(fmt)
            code, zero = ("i", "0") if fmt == "s8" else ("f", "0.0")
            for i in range(4):
                ir = ir.replace(f" %C{i}," if i < 3 else " %C3)",
                                f" {zero}," if i < 3 else f" {zero})")
            a, b, c, d = tile(fmt, 13)
            words = "<128" + code
            expected = pack(code, [v-u for u, v in zip(struct.unpack(words, c), struct.unpack(words, d))])
            with self.subTest(fmt=fmt):
                image = compile_ir(ir, schedule_mode="tuned")
                self.assertRegex(image.sass, r"MMA\..*, RZ;")
                self.assertEqual(launch(image, [bytes(512), a, b, c], block=32)[0], expected)
                if code == "f":
                    signed = compile_ir(ir.replace("float 0.0", "float -0.0", 1))
                    self.assertNotRegex(signed.sass, r"MMA\..*, RZ;")

    def test_capacity_padding(self):
        for fmt in MMA:
            image = compile_ir(inline(fmt))
            self.assertEqual(len(image.padding), 1)
            pc = image.ids.index(next(iter(image.padding)))
            self.assertEqual(image.machine.instructions[pc].opcode, "NOP")
            self.assertTrue(image.machine.instructions[pc + 1].opcode.startswith("STG.E.128"))
            self.assertEqual(len(image.ids), len(image.machine.instructions))
            if image.allocation.banks:
                self.assertEqual(len(image.ids), len(image.allocation.banks.instructions))
            self.assertEqual(image.sass.count("NOP;"), 1)
            image.machine.verify_schedule()

    def test_chain_padding(self):
        # Adjacent accumulator hazards share endpoints. Each transfer can
        # require a second repair once the reuse bits limit a stall field.
        ir = inline("bf16")
        line = next(x for x in ir.splitlines() if "asm sideeffect" in x)
        chain = [line.replace("%D =", f"%v{i} =").replace("%C)", f"%v{i-1})")
                 for i in range(1, 25)]
        ir = ir.replace(line, "\n".join(chain).replace("%v0)", "%C)"))
        ir = ir.replace("float> %D,", "float> %v24,")
        with patch("assembler.import_sass", wraps=assembler.import_sass) as imports:
            image = compile_ir(ir)
        # Ignore the one-off checks of each isolated inline template.
        full = sum("#fn " in call.args[0] for call in imports.call_args_list)
        self.assertTrue(1 <= full <= 6, full)
        self.assertEqual(len(image.padding), image.sass.count("NOP;"))
        self.assertGreaterEqual(len(image.padding), 24)
        self.assertTrue(set(image.padding).issubset(image.ids))
        image.machine.verify_schedule()

    def test_insert_inside_template(self):
        for prefix in ("", "br label %body\nbody:\n"):
            ir = inline("bf16").replace("  %D =", prefix + "  %D =")
            # A template can have a dependency between two of its own issue slots.
            ir = ir.replace('$3;"', '$3; MOV ${0:0}, ${0:0};"')
            image = compile_ir(ir)
            self.assertEqual(len(image.padding), 1)
            pc = image.ids.index(next(iter(image.padding)))
            self.assertEqual(image.ids[pc - 1], image.ids[pc + 1])
            explicit = compile_ir(ir.replace("$3; MOV", "$3; NOP; MOV"))
            self.assertFalse(explicit.padding)
            self.assertEqual(explicit.cubin, image.cubin)

    @GPU
    def test_tiles(self):
        for fmt in MMA:
            a, b, c, d = [b"".join(data) for data in zip(*(tile(fmt, n) for n in range(8)))]
            for mode in ("default", "tuned"):
                with self.subTest(fmt=fmt, mode=mode):
                    image = compile_ir(inline(fmt), schedule_mode=mode)
                    out = launch(image, [bytes(len(d)), a, b, c], block=256)
                    self.assertEqual(out, [d, a, b, c])
