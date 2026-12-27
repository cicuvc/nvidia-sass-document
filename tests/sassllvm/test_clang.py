"""Exercise the optional Clang frontend. Only request LLVM IR from Clang."""
from functools import lru_cache
import os
import shutil
import subprocess
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack


@lru_cache
def frontend():
    clang = os.environ.get("SASS_CLANG") or shutil.which("clang++")
    if not clang or b"clang version 23." not in subprocess.check_output([clang, "--version"]):
        raise unittest.SkipTest("put clang++ 23 on PATH or set SASS_CLANG")
    result = subprocess.run([clang, "-x", "cuda", "--cuda-device-only", "--cuda-gpu-arch=sm_120",
                             "-nocudainc", "-nocudalib", "-Wno-unknown-cuda-version",
                             "-O3", "-ffp-contract=fast", "-S", "-emit-llvm",
                             EXAMPLES / "saxpy.cu", "-o", "-"],
                            check=True, capture_output=True)
    return result.stdout


class Clang(unittest.TestCase):
    def test_saxpy(self):
        ir = frontend()
        self.assertIn(b'asm sideeffect "FFMA $0, $1, $2, $3;"', ir)
        for name in ("saxpy", "saxpy_inline"):
            image = compile_ir(ir, kernel=name)
            self.assertEqual(image.sass.count("FFMA "), 1, image.sass)
            self.assertNotIn("FMUL ", image.sass)

    @GPU
    def test_saxpy_gpu(self):
        ir = frontend()
        n = 2041
        xs = pack("f", range(2048))
        ys = pack("f", [2*i for i in range(2048)])
        expect = pack("f", [3.5*i for i in range(n)]) + bytes((2048-n)*4)
        for name in ("saxpy", "saxpy_inline"):
            for mode in ("default", "tuned"):
                image = compile_ir(ir, kernel=name, schedule_mode=mode)
                # Scalar floats are passed as the raw bits of their ABI slots.
                args = [bytes(8192), xs, ys, n, 0x3fc00000]
                self.assertEqual(launch(image, args, block=128, grid=16), [expect, xs, ys])
