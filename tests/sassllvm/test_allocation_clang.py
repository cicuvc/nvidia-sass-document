"""Register windows for Clang's unrolled arithmetic, loops and aligned vectors."""
from functools import lru_cache
from itertools import product
import os
import random
import shutil
import subprocess
import unittest

from sassllvm.allocation import RegisterPressureError, allocate
from sassllvm.compiler import select_ir
from sassllvm.ordering import order
from sassllvm.pipeline import compile_kernel
from sassllvm.uniform import select_uniforms
from test_codegen_gpu import GPU, launch, pack


# The matrix kernel has many simultaneous loads and six accumulators.
# The recurrence rotates four PHIs and exits at a different trip count
# per lane. The butterfly repeatedly packs the same vector components.
SOURCE = b"""
#define KERNEL extern "C" __attribute__((global)) void
#define TID __nvvm_read_ptx_sreg_tid_x()

KERNEL gemv(float *__restrict out, const float *__restrict x, const float *__restrict weights) {
    unsigned t = TID;
    float y[6] = {};
    #pragma unroll
    for (unsigned j = 0; j < 4; ++j) {
       float a = x[t + 128 * j];
       #pragma unroll
       for (unsigned k = 0; k < 6; ++k)
          y[k] += a * weights[6 * j + k];
    }
    #pragma unroll
    for (unsigned k = 0; k < 6; ++k)
        out[128 * k + t] = y[k];
}

KERNEL rotate(unsigned *__restrict out, const unsigned *__restrict x) {
    unsigned t = TID;
    unsigned a = x[t], b = x[t + 128], c = x[t + 256], d = x[t + 384];
    #pragma clang loop unroll(disable)
    for (unsigned n = 1 + (t & 7); n; --n) {
        unsigned next = (a + b) ^ c;
        a = b; b = c; c = d; d = next;
    }
    out[t] = a; out[t + 128] = b; out[t + 256] = c; out[t + 384] = d;
}

typedef float f4 __attribute__((ext_vector_type(4)));
KERNEL butterfly(f4 *__restrict out, const f4 *__restrict x, const f4 *__restrict w) {
    unsigned t = TID;
    f4 a = x[t], b = x[t + 128], c = x[t + 256], d = x[t + 384];
    f4 u = a + b, v = a - b, p = c + d, q = c - d;
    f4 h = w[t];
    out[t] = p * h + u;
    out[t + 128] = q * h + v;
    out[t + 256] = u - p * h;
    out[t + 384] = v - q * h;
}
"""

WINDOWS = {"rotate": 4, "gemv": 4, "butterfly": 6}


@lru_cache
def ir():
    clang = os.environ.get("SASS_CLANG") or shutil.which("clang++")
    if not clang or b"clang version 23." not in subprocess.check_output([clang, "--version"]):
        raise unittest.SkipTest("put clang++ 23 on PATH or set SASS_CLANG")
    cmd = [clang, "-x", "cuda", "--cuda-device-only", "--cuda-gpu-arch=sm_120",
           "-nocudainc", "-nocudalib", "-Wno-unknown-cuda-version", "-O3",
           "-ffp-contract=fast", "-S", "-emit-llvm", "-", "-o", "-"]
    return subprocess.run(cmd, input=SOURCE, check=True, capture_output=True).stdout


def vectors(name):
    # Small integers make the floating-point products and sums exact,
    # including when the compiler contracts multiplications and additions.
    rng = random.Random(120)
    if name == "gemv":
        x = [rng.randrange(-11, 12) for _ in range(512)]
        w = [rng.randrange(-7, 8) for _ in range(24)]
        y = [sum(x[t + j*128] * w[k + 6*j] for j in range(4))
             for k in range(6) for t in range(128)]
        return pack("f", y), [pack("f", x), pack("f", w)]
    if name == "rotate":
        x = [rng.getrandbits(32) for _ in range(512)]
        y = [0] * 512
        for t in range(128):
            a, b, c, d = x[t::128]
            for _ in range((t & 7) + 1):
                a, b, c, d = b, c, d, ((a + b) & 0xffffffff) ^ c
            y[t::128] = [a, b, c, d]
        return pack("I", y), [pack("I", x)]
    if name == "butterfly":
        x = [rng.randrange(-11, 12) for _ in range(2048)]
        w = [rng.randrange(-7, 8) for _ in range(512)]
        y = [0] * 2048
        for t, h in enumerate(w):
            a, b, c, d = x[t::512]
            u, v, p, q = a + b, a - b, c + d, c - d
            y[t::512] = [p*h + u, q*h + v, u - p*h, v - q*h]
        return pack("f", y), [pack("f", x), pack("f", w)]
    raise AssertionError(name)


class ClangPressure(unittest.TestCase):
    def test_register_windows(self):
        for name, window in WINDOWS.items():
            with self.subTest(kernel=name):
                kernel = order(select_ir(ir(), kernel=name))
                direct = allocate(kernel, bank_aware=False)
                self.assertGreater(direct.pressure["R"], window)
                if name == "rotate":
                    self.assertTrue(direct.coalesced)
                if name == "butterfly":
                    self.assertTrue(direct.word_aliases)
                    # Four STG data words and a two-word address are
                    # required at once, even if all values can spill.
                    with self.assertRaisesRegex(RegisterPressureError, "6 simultaneous R"):
                        allocate(kernel, max_regs=5, spill=True)
                tight = allocate(kernel, max_regs=window, bank_aware=False,
                                 spill=True, rematerialize=True)
                self.assertLessEqual(tight.usage["R"], window)
                self.assertTrue(tight.spills)
                self.assertTrue(tight.frame_size)

    @GPU
    def test_spilled_kernels(self):
        for name, window in WINDOWS.items():
            k = select_ir(ir(), kernel=name)
            u = select_uniforms(k)
            expected, inputs = vectors(name)
            configs = [(window, True, "default", "tuned", True)]
            if os.environ.get("SASSLLVM_STRESS") == "1":
                configs = product((window, 12), (False, True), ("source", "default", "pressure"),
                                  ("default", "tuned"), (False, True))
            for limit, uniform, strategy, mode, remat in configs:
                with self.subTest(kernel=name, limit=limit, uniform=uniform, order=strategy,
                                  mode=mode, remat=remat):
                    selected = order(u if uniform else k, strategy=strategy)
                    image = compile_kernel(selected, max_regs=limit, schedule_mode=mode,
                                           rematerialize=remat, spill=True)
                    self.assertLessEqual(image.allocation.usage["R"], limit)
                    actual = launch(image, [bytes(len(expected)), *inputs], block=128)
                    self.assertEqual(actual, [expected, *inputs])
