"""Differential checks at signed and unsigned overflow boundaries."""
import random
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack


def pair(op, w, sat):
    ty = f"i{w}"
    name = f"llvm.{op}." + ("sat" if sat else "with.overflow") + f".{ty}"
    result = ty if sat else f"{{ {ty}, i1 }}"
    call = f"call {result} @{name}({ty} %x, {ty} %y)"
    decl = f"declare {result} @{name}({ty}, {ty})"
    if sat:
        body = f"%r = {call}"
    else:
        body = f"""
          %pair = {call}
          %r = extractvalue {result} %pair, 0
          %ov = extractvalue {result} %pair, 1
          %bit = zext i1 %ov to {ty}
          %flag = getelementptr {ty}, ptr %dst, i32 256
          store {ty} %bit, ptr %flag, align {w//8}
        """
    return map_ir(ty, body, decls=decl)


def vectors(w):
    mask = (1 << w)-1
    edge = (0, 1, 2, 3, mask, mask-1, mask//2, mask//2+1, mask//2+2,
            1 << (w//2), (1 << (w//2))-1)
    rng = random.Random(9123+w)
    pairs = [(x, y) for x in edge for y in edge]
    pairs += [(rng.getrandbits(w), rng.getrandbits(w)) for _ in range(256-len(pairs))]
    return zip(*pairs)


def reference(op, w, sat, xs, ys):
    mask = (1 << w)-1
    lo, hi = (-(1 << (w-1)), mask//2) if op[0] == "s" else (0, mask)
    result, flags = [], []
    for x, y in zip(xs, ys):
        x = x if x <= hi else x-mask-1
        y = y if y <= hi else y-mask-1
        if op.endswith("add"):
            val = x+y
        elif op.endswith("sub"):
            val = x-y
        elif op.endswith("mul"):
            val = x*y
        else:
            val = x << y
        flags.append(int(val < lo or val > hi))
        result.append((min(hi, max(lo, val)) if sat else val) & mask)
    return result if sat else result + flags


def cases():
    for w, fmt in ((8, "B"), (16, "H"), (32, "I"), (64, "Q")):
        for sat in (False, True):
            for sign in ("u", "s"):
                for op in ("add", "sub", "shl" if sat else "mul"):
                    yield w, fmt, sign+op, sat


class Overflow(unittest.TestCase):
    def test_shapes(self):
        for w, fmt, op, sat in cases():
            with self.subTest(w=w, op=op, sat=sat):
                image = compile_ir(pair(op, w, sat))
                if w == 32 and op == "uadd" and not sat:
                    self.assertRegex(image.sass, r"IADD R\d+, P\d+,")
                if w == 32 and op.endswith("mul"):
                    self.assertIn("IMAD.HI", image.sass)
                if w == 64 and op.endswith("mul"):
                    self.assertIn("IMAD.WIDE.U32", image.sass)

    @GPU
    def test_gpu(self):
        for w, fmt, op, sat in cases():
            with self.subTest(w=w, op=op, sat=sat):
                image = compile_ir(pair(op, w, sat), schedule_mode="tuned")
                xs, ys = vectors(w)
                if op.endswith("shl"):
                    ys = [y % w for y in ys]
                want = pack(fmt, reference(op, w, sat, xs, ys))
                got = launch(image, [bytes(len(want)), pack(fmt, xs), pack(fmt, ys)], block=256)[0]
                self.assertEqual(got, want)
