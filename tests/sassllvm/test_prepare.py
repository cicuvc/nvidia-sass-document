"""Opt-in Clang preparation and binding survival across scalar replacement."""
import shutil
import subprocess
import sys
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack


SQUARE = """
define internal i32 @square(i32 %x) noinline optnone "sass.reserve"="R2" {
  %local = alloca i32, align 4
  store i32 %x, ptr %local, align 4
  %load = load i32, ptr %local, align 4, !sass.bind !0
  %sq = mul i32 %load, %load
  ret i32 %sq
}
define internal i32 @helper(i32 %a) {
  %ret = call i32 @square(i32 %a), !sass.bind !1
  %plus = add i32 %ret, 7
  ret i32 %plus
}
define ptx_kernel void @foo(ptr %dst, i32 %a) noinline optnone "sass.reserve"="R3" {
  %value = call i32 @helper(i32 %a)
  store i32 %value, ptr %dst
  ret void
}
!0 = !{!"R12"}
!1 = !{!"R13"}
"""


def clang_ir(test, bitcode):
    clang = shutil.which("clang++")
    if not clang:
        test.skipTest("needs Clang with sm_120 frontend support")
    cmd = [clang, "-x", "cuda", "--cuda-device-only", "--cuda-gpu-arch=sm_120",
           "-nocudainc", "-nocudalib", "-O0", "-emit-llvm", "-c" if bitcode else "-S",
           str(EXAMPLES/"affine_map.cu"), "-o", "-"]
    run = subprocess.run(cmd, capture_output=True)
    diag = run.stderr.decode(errors="replace")
    if run.returncode and ("unknown CUDA" in diag or "unsupported CUDA" in diag or
                           "invalid target ID" in diag or "unknown target" in diag):
        test.skipTest("installed Clang lacks sm_120 frontend")
    test.assertEqual(run.returncode, 0, diag)
    return run.stdout


class Prepare(unittest.TestCase):
    def test_bound_values(self):
        with self.assertRaisesRegex(ValueError, "multiple definitions"):
            select_ir(SQUARE)
        with self.assertRaisesRegex(ValueError, "device calls"):
            select_ir(SQUARE, kernel="foo")
        k = select_ir(SQUARE, prepare=True)
        self.assertEqual(k.name, "foo")
        self.assertEqual(len(k.aliases), 2)
        self.assertEqual(set(dict(k.aliases).values()), {"load", "ret"})
        self.assertEqual(set(k.reserved), {("R", 2), ("R", 3)})
        result = compile_ir(SQUARE, prepare=True)
        self.assertIn("LDC R12,", result.sass)
        self.assertIn("IMAD R13, R12, R12, RZ", result.sass)
        self.assertIn("IADD ", result.sass)

    def test_multiple_entries(self):
        ir = SQUARE + "\ndefine ptx_kernel void @other() { ret void }"
        with self.assertRaisesRegex(ValueError, "multiple definitions"):
            select_ir(ir, prepare=True)
        self.assertEqual(select_ir(ir, kernel="other", prepare=True).name, "other")
        self.assertEqual(select_ir(ir, kernel="foo", prepare=True).name, "foo")

    def test_diagnostics(self):
        for ir, error in (
            ("define void @k(){ call void @k() ret void }", "recursive"),
            ("define void @k(ptr %f){ call void %f() ret void }", "direct device call"),
            ("declare void @f() define void @k(){ call void @f() ret void }", "definition"),
            ("define void @k(i32 %n){ %p = alloca i32, i32 %n store volatile i32 0, ptr %p ret void }", "alloca"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                select_ir(ir, prepare=True)
        with self.assertRaisesRegex(ValueError, "boolean"):
            select_ir(SQUARE, prepare=1)

    def test_cli(self):
        result = subprocess.run([sys.executable, "-m", "sassllvm", "-", "--prepare", "--dump-mir"],
                                input=SQUARE, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Prepared LLVM IR", result.stderr)
        self.assertIn("IMAD R13, R12", result.stdout)

    def test_clang(self):
        for bitcode in (False, True):
            ir = clang_ir(self, bitcode)
            if not bitcode:
                self.assertIn(b"alloca ", ir)
            im = compile_ir(ir, prepare=True)
            self.assertEqual(im.allocation.kernel.name, "affine_map")
            self.assertTrue(any(i.effect == "inline" and i.text.startswith("IMAD ")
                                for i in im.allocation.kernel.instructions))

    @GPU
    def test_gpu(self):
        self.assertEqual(launch(compile_ir(SQUARE, prepare=True), [bytes(4), 23])[0],
                         pack("I", [23*23+7]))
        im = compile_ir(clang_ir(self, True), prepare=True, schedule_mode="tuned")
        n = 885
        result = launch(im, [bytes(4096), pack("I", range(1024)), n, 17, 99], grid=8, block=128)[0]
        self.assertEqual(result, pack("I", [i*17+99 if i < n else 0 for i in range(1024)]))
