"""Differential tests of typed integer intrinsics, including zero and wrap."""
import random
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, launch, map_ir, pack


def call(op, w, *, flag=False, amount=None, rotate=False):
    ty = f"i{w}"
    args = [(ty, "%x")]
    if op in ("ctlz", "cttz", "abs"):
        args.append(("i1", str(flag).lower()))
    if op in ("smin", "smax", "umin", "umax"):
        args.append((ty, "%y"))
    if op in ("fshl", "fshr"):
        args.append((ty, "%x" if rotate else "%y"))
        args.append((ty, "%y" if amount is None else str(amount)))
    formals = ", ".join(t for t, _ in args)
    actual = ", ".join(f"{t} {v}" for t, v in args)
    name = f"llvm.{op}.{ty}"
    return map_ir(ty, f"%r = call {ty} @{name}({actual})",
                  decls=f"declare {ty} @{name}({formals})")


def expected(op, x, y, w, amount=None, rotate=False):
    mask = (1 << w) - 1
    shift = (y if amount is None else amount) % w
    joined = (x << w) | (x if rotate else y)
    sign = 1 << (w-1)
    def signed(x):
        return x - 2*sign if x & sign else x
    def reverse(x):
        return int(f"{x:0{w}b}"[::-1], 2)
    if op == "fshl":
        return (joined >> (w-shift)) & mask
    if op == "fshr":
        return (joined >> shift) & mask
    if op == "ctpop":
        return x.bit_count()
    if op == "ctlz":
        return w-x.bit_length()
    if op == "cttz":
        return (x & -x).bit_length()-1 if x else w
    if op == "bitreverse":
        return reverse(x)
    if op == "bswap":
        return int.from_bytes(x.to_bytes(w//8, "little"), "big")
    if op == "abs":
        return abs(signed(x)) & mask
    if op in ("smin", "smax", "umin", "umax"):
        func = min if op.endswith("min") else max
        return func(signed(x), signed(y)) & mask if op.startswith("s") else func(x, y)
    raise AssertionError(op)


class BitOps(unittest.TestCase):
    def test_native_word_forms(self):
        ops = {"ctpop": "POPC", "bswap": "PRMT", "bitreverse": "BREV",
               "ctlz": "FLO.U32", "cttz": "BREV", "abs": "IABS",
               "fshl": "SHF.L.W.U32.HI", "fshr": "SHF.R.W.U32",
               "umin": "VIMNMX.U32", "smax": "VIMNMX.S32"}
        for op, mnemonic in ops.items():
            with self.subTest(op=op):
                self.assertIn(mnemonic+" ", compile_ir(call(op, 32)).sass)
        self.assertIn("FLO.U32.SH ", compile_ir(call("ctlz", 32, flag=True)).sass)
        self.assertIn("IMNMX.S64 ", compile_ir(call("smin", 64)).sass)
        immediate = compile_ir(call("fshl", 32, amount=67)).sass
        self.assertNotIn("MOV32I", immediate)
        self.assertRegex(immediate, r"SHF.L.W.U32.HI R\d+, R\d+, 0x3, R\d+")

    def test_every_width_selects(self):
        for w in (8, 16, 32, 64):
            for op in ("ctpop", "bswap", "bitreverse", "ctlz", "cttz", "abs",
                       "umin", "smax", "fshl", "fshr"):
                if w == 8 and op == "bswap":
                    continue
                with self.subTest(width=w, op=op):
                    compile_ir(call(op, w)).machine.verify_schedule()

    @GPU
    def test_differential(self):
        for w, fmt in ((8, "B"), (16, "H"), (32, "I"), (64, "Q")):
            mask = (1 << w)-1
            rng = random.Random(w*473)
            xs = [0, 1, 2, mask, mask-1, mask//2, mask//2+1, mask//2+2]
            xs += [rng.getrandbits(w) for _ in range(256-len(xs))]
            ys = [0, 1, w-1, w, w+1, mask, 31, 32, 33, 63, 64, 65]
            ys += [rng.getrandbits(w) for _ in range(256-len(ys))]
            for op in ("ctpop", "bswap", "bitreverse", "ctlz", "cttz", "abs",
                       "umin", "smax", "smin", "umax", "fshl", "fshr"):
                if w == 8 and op == "bswap":
                    continue
                opts = [{}]
                if op in ("fshl", "fshr"):
                    opts.extend([{"amount": w//2+5}, {"rotate": True}, {"rotate": True, "amount": 64}])
                if op in ("ctlz", "cttz"):
                    opts.append({"flag": True})
                for attrs in opts:
                    with self.subTest(width=w, op=op, **attrs):
                        image = compile_ir(call(op, w, **attrs), schedule_mode="tuned")
                        vx = [x or 1 for x in xs] if attrs.get("flag") else xs
                        want = [expected(op, x, y, w, attrs.get("amount"), attrs.get("rotate"))
                                for x, y in zip(vx, ys)]
                        out = launch(image, [bytes(len(xs)*w//8), pack(fmt, vx), pack(fmt, ys)],
                                     block=256)[0]
                        self.assertEqual(out, pack(fmt, want))
