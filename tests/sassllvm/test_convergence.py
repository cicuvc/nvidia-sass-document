"""Reconvergence and negative CFG cases for full-mask collectives."""
import random
import unittest

from sassllvm import compile_ir
from sassllvm.pipeline import timing_options
from test_codegen_gpu import EXAMPLES, GPU, TID, launch, pack


SHFL = "declare i32 @llvm.nvvm.shfl.sync.bfly.i32(i32, i32, i32, i32)"
WARP = "declare void @llvm.nvvm.bar.warp.sync(i32)"
JOIN = f"""
{TID}
{SHFL}
{WARP}
define void @join(ptr %out) {{
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %p = trunc i32 %t to i1
  br i1 %p, label %odd, label %even
odd:
  %x = add i32 %t, 100
  br label %join
even:
  %y = add i32 %t, 777
  br label %join
join:
  %v = phi i32 [%x,%odd], [%y,%even]
  %z = call i32 @llvm.nvvm.shfl.sync.bfly.i32(i32 -1, i32 %v, i32 1, i32 31)
  %i = zext i32 %t to i64
  %dst = getelementptr i32, ptr %out, i64 %i
  store i32 %z, ptr %dst
  ret void
}}
"""
TAIL = (EXAMPLES / "reduce_tail.ll").read_bytes()


class Reconvergence(unittest.TestCase):
    def test_no_duplicate_warpsync(self):
        explicit = JOIN.replace("  %z =", "  call void @llvm.nvvm.bar.warp.sync(i32 -1)\n  %z =")
        for ir in (JOIN, explicit):
            im = compile_ir(ir)
            self.assertEqual(im.sass.count("WARPSYNC.ALL"), 1)
            self.assertLess(im.sass.index("WARPSYNC.ALL"), im.sass.index("SHFL.BFLY"))

    def test_partial_and_repeated_rejected(self):
        partial = JOIN.replace("%y = add i32 %t, 777\n  br label %join", "ret void")
        partial = partial.replace("%v = phi i32 [%x,%odd], [%y,%even]", "%v = add i32 %x, 0")
        cycle = JOIN.replace("  ret void", """  br i1 %p, label %odd, label %done
        done:
          ret void""")
        for src in (partial, cycle):
            with self.assertRaisesRegex(ValueError, "reconverged"):
                compile_ir(src)

    def test_cta_and_warp_joins(self):
        image = compile_ir(TAIL, schedule_mode="tuned")
        self.assertEqual(image.sass.count("WARPSYNC.ALL"), 3)
        self.assertEqual(image.sass.count("REDUX.SUM"), 2)
        self.assertEqual(image.sass.count("BAR.SYNC"), 1)
        image.machine.verify_schedule(latency_profile=timing_options("tuned")[1])

    @GPU
    def test_split_shuffle(self):
        for schedule in ("default", "tuned"):
            image = compile_ir(JOIN, schedule_mode=schedule)
            for n in (32, 64, 128, 1024):
                result = launch(image, [bytes(n*4)], block=n)[0]
                self.assertEqual(result, pack("I", [(i ^ 1) + (100 if i%2 == 0 else 777)
                                                    for i in range(n)]))

    @GPU
    def test_guarded_cta_reduction(self):
        rng = random.Random(741)
        vals = [rng.getrandbits(32) for _ in range(128*33)]
        src = pack("I", vals)
        for profile in ("default", "tuned"):
            for order in ("default", "pressure"):
                image = compile_ir(TAIL, schedule_mode=profile, order_strategy=order)
                for n in (0, 1, 15, 32, 45, 127, 128, 129, 4079, 4224):
                    with self.subTest(profile=profile, order=order, n=n):
                        ref = [sum(vals[k*128:min(n,k*128+128)]) & 0xffffffff for k in range(33)]
                        self.assertEqual(launch(image, [b"\xa5"*132, src, n], block=128, grid=33),
                                         [pack("I", ref), src])
