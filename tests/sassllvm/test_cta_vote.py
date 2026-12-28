"""Blocking RED barriers have a CTA-wide predicate or population result."""
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, launch, pack
from tools.cubin_reader import ELFReader, parse_eiattr


VOTE = (EXAMPLES / "cta_vote.ll").read_text()
SAME = VOTE.replace("i32 1, i1 %p", "i32 0, i1 %p").replace(".aligned.all", ".all")
GUARD = """
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i1 @llvm.nvvm.barrier.cta.red.or.all(i32, i1)
declare void @llvm.nvvm.barrier.cta.sync.all(i32)
define void @guard(ptr %out) {
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %p = icmp eq i32 %t, 0
  %any = call i1 @llvm.nvvm.barrier.cta.red.or.all(i32 3, i1 %p)
  br i1 %any, label %bar, label %done
bar:
  call void @llvm.nvvm.barrier.cta.sync.all(i32 0)
  br label %done
done:
  ret void
}
"""


def expected(threads, n):
    count = min(threads, n)
    bits = (int(count != 0) << 16) | (int(count == threads) << 17)
    return pack("I", [count | bits] * threads)


class CtaVote(unittest.TestCase):
    def test_sass_and_metadata(self):
        for slot in (0, 1, 3, 15):
            ir = VOTE.replace("i32 1, i1 %p", f"i32 {slot}, i1 %p")
            image = compile_ir(ir)
            ops = [i for i in image.allocation.kernel.instructions if i.origin.startswith("BAR_")]
            self.assertEqual([i.origin for i in ops], ["BAR_POPC", "BAR_OR", "BAR_AND"])
            for op in ops:
                self.assertEqual(op.effect, "fence")
                self.assertIn("; B2R.RESULT ", op.text)
            info = ELFReader(image.cubin).section(".nv.info._Z8cta_vote")
            self.assertEqual(dict(parse_eiattr(info))[0x4c], bytes([slot + 1]))
        with self.assertRaisesRegex(ValueError, "barrier number"):
            select_ir(VOTE.replace("i32 0, i1 %p", "i32 16, i1 %p"))

    def test_uniform_and_divergent_branches(self):
        self.assertIn("BAR.SYNC", compile_ir(GUARD).sass)
        with self.assertRaisesRegex(ValueError, "reconverged"):
            compile_ir(GUARD.replace("br i1 %any", "br i1 %p"))
        with self.assertRaisesRegex(ValueError, "reconverged"):
            compile_ir(GUARD.replace("br i1 %any", "br i1 %p").replace(
                "call void @llvm.nvvm.barrier.cta.sync.all(i32 0)",
                "%r = call i1 @llvm.nvvm.barrier.cta.red.or.all(i32 0, i1 %p)"))

    def test_simulator(self):
        from sassllvm.editor import Session
        from sassllvm.editor_validation import ValidationError, find_semu

        try:
            find_semu()
        except ValidationError as error:
            self.skipTest(str(error))
        session = Session(select_ir(VOTE), allow_execution="semu")
        cases = [{"block": [64], "args": [{"buffer": "out"}, {"int": n}],
                  "buffers": {"out": {"size": 256}}, "expected": {"out": expected(64, n).hex()}}
                 for n in (0, 19, 64)]
        result = session.dispatch({"op": "validate", "base": session.revision, "cases": cases,
                                   "edits": [{"op": "order"}]})
        self.assertTrue(result["ok"], result)

    @GPU
    def test_result_latch(self):
        for ir in (VOTE, SAME):
            for mode in ("default", "tuned"):
                image = compile_ir(ir, schedule_mode=mode)
                for threads in (32, 37, 128, 1024):
                    for n in (0, 1, 32, threads - 1, threads):
                        with self.subTest(aligned=ir == VOTE, mode=mode, threads=threads, n=n):
                            self.assertEqual(launch(image, [bytes(threads * 4), n], block=threads),
                                             [expected(threads, n)])
