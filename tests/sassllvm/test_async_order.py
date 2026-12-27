"""Shared-memory contention before async writes, including CFG joins."""
import os
import unittest

from sassllvm import compile_ir
from sassllvm.staging import protected_copies
from test_async import copy_kernel
from test_codegen_gpu import GPU, TID, launch, pack

DUMMY = "@!PT LDS RZ, [RZ]"


def contention(order):
    # Each thread owns two 128-byte-strided words. Every warp generates
    # 32-way bank conflicts, with no inter-thread data races.
    store = "store volatile i32 %old, ptr addrspace(3) %target"
    read = "%x = load volatile i32, ptr addrspace(3) %target"
    press = [f"%v{i} = load volatile i32, ptr addrspace(3) %other" for i in range(16)]
    reduce = [f"%s{i+1} = xor i32 %s{i}, %v{i}" for i in range(16)]
    before = "\n".join(press)
    after = "\n".join(reduce)
    return f"""
    {TID}
    declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
    declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
    declare void @llvm.nvvm.cp.async.ca.shared.global.4(ptr addrspace(3), ptr addrspace(1))
    declare void @llvm.nvvm.cp.async.wait.all()
    @a = internal addrspace(3) global [4096 x i32] undef, align 128
    @b = internal addrspace(3) global [4096 x i32] undef, align 128
    define void @test(ptr %out, ptr addrspace(1) %src) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %b = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
      %offset = mul i32 %b, 128
      %i = add i32 %offset, %t
      %old = add i32 %i, 285212672
      %bank = mul i32 %t, 32
      %target = getelementptr i32, ptr addrspace(3) @a, i32 %bank
      %other = getelementptr i32, ptr addrspace(3) @b, i32 %bank
      %s = getelementptr i32, ptr addrspace(1) %src, i32 %t
      %dst = getelementptr <2 x i32>, ptr %out, i32 %i
      store volatile i32 %t, ptr addrspace(3) %other
      {store if order == 'read' else ''}
      call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
      {before}
      {store if order != 'read' else ''}
      {read if order != 'waw' else ''}
      call void @llvm.nvvm.cp.async.ca.shared.global.4(ptr addrspace(3) %target,
                                                       ptr addrspace(1) %s)
      call void @llvm.nvvm.cp.async.wait.all()
      {read if order == 'waw' else ''}
      call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
      %s0 = load i32, ptr addrspace(3) %target
      {after}
      %pair = insertelement <2 x i32> poison, i32 %x, i32 0
      %pair2 = insertelement <2 x i32> %pair, i32 %s16, i32 1
      store <2 x i32> %pair2, ptr %dst, align 8
      ret void
    }}
    """


class AsyncOrder(unittest.TestCase):
    def test_dirty_incoming_path(self):
        def block(name, ops, successors):
            return {"id": name, "instructions": [{"op": op} for op in ops],
                    "successors": successors}
        blocks = [
            block("head", ["CP_ASYNC"], ["cond"]),
            block("cond", ["CP_ASYNC_Z", "CP_ASYNC"], ["body", "end"]),
            block("body", ["LDS"], ["join"]),
            block("join", ["IADD"], ["cond"]),
            block("end", ["MATRIX_STORE1", "CP_ASYNC", "INLINEASM", "CP_ASYNC_Z"], []),
        ]
        self.assertEqual(protected_copies(blocks), {("cond", 0), ("end", 1), ("end", 3)})

    def test_guard_placement(self):
        self.assertNotIn(DUMMY, compile_ir(copy_kernel(4)).sass)
        for order in ("read", "war", "waw"):
            im = compile_ir(contention(order))
            self.assertEqual(im.sass.count(DUMMY), 3)
            self.assertGreaterEqual(im.sass.count("LDS "), 21)
            self.assertLess(im.sass.rindex(DUMMY), im.sass.index("LDGSTS."))

    @GPU
    def test_shared_order(self):
        grid = 1024 if os.environ.get("SASSLLVM_STRESS") == "1" else 37
        n = grid * 128
        values = [0xa5000000 + i*4 for i in range(128)]
        for order in ("read", "war", "waw"):
            expected = bytearray()
            for i in range(n):
                x = y = values[i % 128]
                if order != "waw":
                    x = 0x11000000 + i
                expected.extend(pack("I", (x, y)))
            for mode in ("default", "tuned"):
                im = compile_ir(contention(order), schedule_mode=mode)
                for rep in range(8 if grid == 1024 else 1):
                    with self.subTest(order=order, mode=mode, rep=rep):
                        result = launch(im, [bytes(8*n), pack("I", values)],
                                        block=128, grid=grid)[0]
                        if result != expected:
                            j = next(k for k, pair in enumerate(zip(result, expected))
                                     if pair[0] != pair[1]) // 8 * 8
                            self.fail(f"lane {j//8}: {result[j:j+8].hex()} != {expected[j:j+8].hex()}")


if __name__ == "__main__":
    unittest.main()
