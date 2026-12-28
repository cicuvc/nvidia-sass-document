"""Binary64 midpoint tests with independent integer oracles."""
import math
import random
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, pack
from test_refine import kernel


ONE = 1 << 52
BIAS = 1023
SIGN = 1 << 63


def significand(m, exp):
    """Encode m times 2^(exp-52), for m in [2^52,2^53]."""
    return m + (BIAS - 1 + exp) * ONE


def quotients():
    # A ratio just to either side of the midpoint, Y = 1 + b*2^-52.
    # Choose k so k*b / (2^52 + b) is almost a half.
    for b in (1, 2, 3, 4, 17, 29, 129, 257, 1023, 31657, 1 << 22, 1 << 28):
        center = (ONE+b)//(2*b)
        for k in range(center - 3, center + 5):
            x, y = ONE+b+k, ONE+b
            q, r = divmod(x * ONE, y)
            q += (r*2 > y or (r*2 == y and q & 1))
            for exp in (-1022, -1, 0, 17, 1023):
                yield significand(x, exp), significand(y, 0), significand(q, exp)

    # Each subnormal output grid has different halfway cases. Test both
    # even and odd retained values, including a carry to the minimum normal.
    for shift in range(1, 54):
        h = 1 << (shift - 1)
        for prefix in (ONE, ONE + 2*h, 2*ONE - 2*h, 2*ONE - 4*h):
            for off in (-2, -1, 0, 1, 2):
                x = prefix + h + off
                if ONE <= x < 2*ONE:
                    q, r = divmod(x, 2*h)
                    q += (r > h or (r == h and q & 1))
                    yield x, significand(ONE, shift), q
    # Non-power-of-two divisors put the exact rational slightly above or
    # below an apparent midpoint. The residual sign must survive scaling.
    for shift in range(1, 54):
        h = 1 << (shift - 1)
        for b in (ONE + 1, ONE + 5, ONE + 32767, (5*ONE)//4 - 3):
            for prefix in (ONE, ONE + 2*h, 2*ONE - 2*h, 0):
                mid = prefix + h
                if not ONE <= mid < 2*ONE:
                    continue
                close = mid*b // ONE
                for a in range(close-2, close+4):
                    if not b <= a < 2*ONE:
                        continue
                    q, r = divmod(a*ONE, b << shift)
                    q += (r > b*h or (r == b*h and q & 1))
                    yield a, significand(b, shift), q
    for shift in (53, 54, 55, 1023):
        for delta in range(5):
            # At shift 53 the exact tie 2^-1075 rounds down to zero.
            yield ONE + delta, significand(ONE, shift), int(shift == 53 and delta != 0)


def roots():
    rng = random.Random(12461)
    for j in [0, 1, 2, ONE - 1, ONE - 2] + [rng.randrange(ONE) for _ in range(507)]:
        m = ONE + j
        # The square of the exact midpoint, in units 2^-106.
        boundary = (2*m + 1)**2
        e = int(boundary >= (1 << 107))
        for n in (boundary >> (54+e), (boundary >> (54+e)) + 1):
            a = n << (52 + e)
            if a >= 4*ONE*ONE:
                continue
            root = math.isqrt(a)
            rounded = root + (a - root*root > root)
            for scale in (-511, 0, 511):
                yield significand(n, e + 2*scale), 0, significand(rounded, scale)


@GPU
class Rounding(unittest.TestCase):
    def exercise(self, op, samples):
        cases = list(samples)
        if op == "fdiv":
            cases.extend([(x | SIGN, y, r | SIGN) for x, y, r in cases])
        cases.extend([cases[0]] * (-len(cases) % 256))
        xs, ys, expected = (pack("Q", words) for words in zip(*cases))
        for mode in ("default", "tuned"):
            for order in ("default", "pressure"):
                with self.subTest(mode=mode, order=order):
                    im = compile_ir(kernel("double", op, grid=True), schedule_mode=mode,
                                    order_strategy=order)
                    actual = launch(im, [bytes(len(expected)), xs, ys],
                                    block=256, grid=len(cases)//256)[0]
                    if actual != expected:
                        offset = next(k for k in range(0, len(expected), 8)
                                      if actual[k:k+8] != expected[k:k+8])
                        x, y, want = cases[offset//8]
                        got = int.from_bytes(actual[offset:offset+8], "little")
                        self.fail(f"{op} {x:#x} {y:#x} got {got:#x} expected {want:#x}")

    def test_division(self):
        self.exercise("fdiv", quotients())

    def test_square_roots(self):
        self.exercise("sqrt", roots())
