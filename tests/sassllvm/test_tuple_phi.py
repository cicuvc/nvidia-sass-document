"""Recover complete machine tuples across scalar PHIs without changing edge order."""
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack


def recurrence(width, *, permute=False, extra=False, bound=""):
    ty = f"<{width} x i32>"
    phis, vector, parts = [], [], []
    prev = "poison"
    for i in range(width):
        source = (i + 1) % width if permute else i
        edges = [f"[{101 + i}, %entry]", f"[%d{source}, %loop]"]
        if i % 2:
            edges.reverse()
        phis.append(f"%c{i} = phi i32 " + ", ".join(edges))
        vector.append(f"%v{i} = insertelement {ty} {prev}, i32 %c{i}, i32 {i}")
        prev = f"%v{i}"
        parts.append(f"%d{i} = extractelement {ty} %x, i32 {i}")
    if bound:
        (phis if bound == "phi" else parts)[0] += ", !sass.bind !0"
    def lines(sequence):
        return "\n      ".join(sequence)

    return f"""
    define void @recurrence(ptr %out, ptr %in) {{
    entry:
      br label %loop
    loop:
      %i = phi i32 [0, %entry], [%next, %loop]
      {lines(phis)}
      %pos = zext i32 %i to i64
      %src = getelementptr {ty}, ptr %in, i64 %pos
      %dst = getelementptr {ty}, ptr %out, i64 %pos
      {lines(vector)}
      {"store volatile i32 %c0, ptr %dst" if extra else ""}
      store {ty} {prev}, ptr %dst, align {width*4}
      %x = load {ty}, ptr %src, align {width*4}
      {lines(parts)}
      %next = add i32 %i, 1
      %more = icmp ult i32 %next, 5
      br i1 %more, label %loop, label %exit
    exit:
      ret void
    }}
    !0 = !{{!"R24"}}
    """


JOIN = """
    define void @join(ptr %out, ptr %x, ptr %y, i32 %flag) {
    entry:
      %cond = icmp eq i32 %flag, 0
      br i1 %cond, label %left, label %right
    left:
      %a = load <2 x i32>, ptr %x, align 8
      %a0 = extractelement <2 x i32> %a, i32 0
      %a1 = extractelement <2 x i32> %a, i32 1
      br label %merge
    right:
      %b = load <2 x i32>, ptr %y, align 8
      %b0 = extractelement <2 x i32> %b, i32 0
      %b1 = extractelement <2 x i32> %b, i32 1
      br label %merge
    merge:
      %p = phi i32 [%a0, %left], [%b0, %right]
      %q = phi i32 [%b1, %right], [%a1, %left]
      %lo = insertelement <2 x i32> poison, i32 %p, i32 0
      %v = insertelement <2 x i32> %lo, i32 %q, i32 1
      store <2 x i32> %v, ptr %out, align 8
      ret void
    }
"""


def snapshots(kernel):
    return sorted(kernel.regs[i.defs[0]].width for i in kernel.blocks[0].instructions
                  if i.origin == "PHI")


class TuplePHI(unittest.TestCase):
    def test_both_incoming_tuples(self):
        k = select_ir(JOIN)
        copies = [k.regs[i.defs[0]].width for i in k.instructions if i.origin == "PHI"]
        self.assertEqual(copies, [2, 2, 2])
        self.assertFalse(any(i.word_copies for i in k.instructions))

    @GPU
    def test_branch_edge_order(self):
        image = compile_ir(JOIN)
        data = [pack("I", values) for values in ((7, 11), (13, 17))]
        for flag in (0, 1):
            self.assertEqual(launch(image, [bytes(8), *data, flag]), [data[flag], *data])

    def test_scalar_mma_abi(self):
        kernel = select_ir((EXAMPLES / "bf16_hgemm.ll").read_bytes())
        self.assertEqual(snapshots(kernel), [1, 4])
        loop = kernel.blocks[1].instructions
        mma, = [i for i in loop if i.origin == "MMA"]
        self.assertFalse(any(i.origin == "PACK4" for i in loop))
        self.assertTrue(any(i.copy and i.uses == mma.defs and i.origin == "PHI" for i in loop))

    def test_whole_and_partial_fragments(self):
        for w in (2, 4):
            self.assertEqual(snapshots(select_ir(recurrence(w))), [1, w])
            for options in (dict(permute=True), dict(extra=True),
                            dict(bound="phi"), dict(bound="word")):
                with self.subTest(w=w, options=options):
                    k = select_ir(recurrence(w, **options))
                    self.assertEqual(snapshots(k), [1] * (w + 1))
                    if "bound" in options:
                        self.assertIn(24, dict(k.pins).values())

    @GPU
    def test_loop_edge_order(self):
        for w in (2, 4):
            values = list(range(5*w))
            data = pack("I", values)
            for permute in (False, True):
                expected = list(range(101, 101+w))
                for i in range(0, 4*w, w):
                    row = values[i:i+w]
                    expected.extend(row[1:] + row[:1] if permute else row)
                for order in (False, True):
                    with self.subTest(width=w, permute=permute, order=order):
                        image = compile_ir(recurrence(w, permute=permute), reorder=order)
                        self.assertEqual(launch(image, [bytes(len(data)), data]),
                                         [pack("I", expected), data])


if __name__ == "__main__":
    unittest.main()
