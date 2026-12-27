"""All 128 matrix elements of a tensor-core operation on distinct lane fragments."""
import random
import struct
import unittest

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


def encode(x, fmt):
    if fmt == "bf16":
        return struct.pack("<f", x)[2:]
    if fmt == "f16":
        return struct.pack("<e", x)
    if fmt == "e4m3":
        return bytes([(0x80 if x < 0 else 0) | [0, 0x38, 0x40, 0x44, 0x48][abs(x)]])
    if fmt == "s8":
        return struct.pack("b", x)
    raise ValueError(fmt)


def tile(fmt, seed):
    """Use small exact integers to test the matrix map independently of rounding."""
    rng = random.Random(seed)
    k = 16 if fmt in ("bf16", "f16") else 32
    packed = k // 8
    a = [[rng.randint(-4, 4) for _ in range(k)] for _ in range(16)]
    b = [[rng.randint(-4, 4) for _ in range(8)] for _ in range(k)]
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
                lhs.extend(encode(a[row][offset + j], fmt))
        for word in range(2):
            offset = packed*thread + word*(k//2)
            for j in range(packed):
                rhs.extend(encode(b[offset + j][group], fmt))
        for word in range(4):
            row, col = group + 8*(word//2), thread*2 + word % 2
            acc.append(c[row][col])
            out.append(d[row][col])
    code = "i" if fmt == "s8" else "f"
    return bytes(lhs), bytes(rhs), pack(code, acc), pack(code, out)


class Tensor(unittest.TestCase):
    def test_stall_witness(self):
        with self.assertRaises(StallCapacityError) as failure:
            solve_stalls([1, 1], [Gap(0, 1, 28, "tensor result")], pc_base=42)
        self.assertEqual(failure.exception.path, (42, 43))
        self.assertEqual(failure.exception.deficit, 13)
        self.assertEqual(failure.exception.reason, "tensor result")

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
