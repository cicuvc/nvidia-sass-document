"""Switch lowering, including several IR edges with the same destination."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack
from test_convergence import SHFL


def dispatch(ty, cases, *, repeated=False):
    # In the repeated form, some cases and the default feed the PHI
    # directly. LLVM needs one incoming per edge even for duplicate values.
    arms = []
    choices = []
    values = ["[-1, %entry]" if repeated else "[-1, %miss]"]
    for j, key in enumerate(cases):
        label = "done" if repeated and j % 3 == 1 else f"c{j}"
        arms.append(f"{ty} {key}, label %{label}")
        if label == "done":
            values.append("[-1, %entry]")
        else:
            choices.append(f"{label}: br label %done")
            values.append(f"[{j * 51 + 4}, %{label}]")
    return f"""{TID}
{SHFL}
define void @choose(ptr %out, ptr %in) {{
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %d = getelementptr i32, ptr %out, i32 %t
  %p = getelementptr {ty}, ptr %in, i32 %t
  %x = load {ty}, ptr %p
  switch {ty} %x, label %{"done" if repeated else "miss"} [ {" ".join(arms)} ]
  {"" if repeated else "miss: br label %done"}
  {"  ".join(choices)}
done:
  %v = phi i32 {", ".join(values)}
  %r = call i32 @llvm.nvvm.shfl.sync.bfly.i32(i32 -1, i32 %v, i32 1, i32 31)
  store i32 %r, ptr %d
  ret void
}}"""


CASES = [
    ("i8", "b", (-128, -7, -3, -2, -1, 0, 1, 2, 3, 127)),
    ("i32", "i", tuple(range(16))),
    ("i64", "q", (-(2**63), -(2**32), -7, -1, 0, 1, 7, 2**32 + 1, 2**63 - 1)),
]


class Switch(unittest.TestCase):
    def test_direct_branches(self):
        for prepare in (False, True):
            for repeated in (False, True):
                im = compile_ir(dispatch("i32", range(12), repeated=repeated), prepare=prepare)
                self.assertIn("BRA ", im.sass)
                self.assertNotIn("BRX", im.sass)
                self.assertEqual(im.sass.count("WARPSYNC.ALL"), 1)

    def test_phi_constants_use_path_local_gprs(self):
        for prepare in (False, True):
            im = compile_ir(dispatch("i32", range(40)), prepare=prepare, max_regs=8)
            self.assertLessEqual(im.allocation.usage["R"], 8)
            self.assertFalse(im.allocation.spills)
            self.assertLess(im.sass.count("MOV "), 3)

    def test_loop_invariant_literals(self):
        # The constant is only used on one edge, but moving it onto the
        # loop backedge would rematerialize it on every iteration.
        loop = """define void @k(ptr %out, i32 %n) {
        entry:
          br label %loop
        loop:
          %v = phi i32 [ 13, %entry ], [ 47829, %loop ]
          %i = phi i32 [ 0, %entry ], [ %j, %loop ]
          %j = add i32 %i, 1
          %more = icmp ult i32 %j, %n
          br i1 %more, label %loop, label %end
        end:
          store i32 %v, ptr %out
          ret void
        }"""
        first = compile_ir(loop).sass.split("#def_label")[1]
        self.assertIn(hex(47829), first)

    @GPU
    def test_mixed_lanes(self):
        for ty, fmt, cases in CASES:
            for prepare in (False, True):
                for repeated in (False, True):
                    with self.subTest(ty=ty, prepare=prepare, repeated=repeated):
                        im = compile_ir(dispatch(ty, cases, repeated=repeated), prepare=prepare)
                        xs = list((cases + (-21, 65, 100)) * 16)[:128]
                        table = {k: j * 51 + 4 for j, k in enumerate(cases)
                                 if not repeated or j % 3 != 1}
                        expected = [table.get(xs[i ^ 1], -1) for i in range(128)]
                        got = launch(im, [bytes(512), pack(fmt, xs)], block=128)
                        self.assertEqual(got[0], pack("i", expected))
