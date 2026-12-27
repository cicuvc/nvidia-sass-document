"""Runtime vector element indices and partially aligned vector memory."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack


def rotate(width=4, align=4, *, index="i32", shared=False, pin="", vol=""):
    ty = f"<{width} x i32>"
    space = "ptr addrspace(3)" if shared else "ptr"
    base = "@tile" if shared else "%in"
    n = align // 4
    tile = "@tile = internal addrspace(3) global [520 x i32] undef, align 16" if shared else ""
    staging = f"""%xptr = getelementptr i32, ptr %in, i64 %pos
    %x = load {ty}, ptr %xptr, align {align}
    store {ty} %x, {space} %p, align {align}
    call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)""" if shared else ""
    return f"""
    {TID}
    {tile}
    declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
    define void @rotate(ptr %out, ptr %in) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %id = zext i32 %t to i64
      %off = mul i64 %id, {width}
      %pos = add i64 %off, {n}
      %p = getelementptr i32, {space} {base}, i64 %pos
      %q = getelementptr i32, ptr %out, i64 %pos
      {staging}
      %v = load {vol} {ty}, {space} %p, align {align}{pin}
      %i = and {index} {"%id" if index == "i64" else "%t"}, {width-1}
      %j = xor {index} %i, {width-1}
      %elem = extractelement {ty} %v, {index} %i
      %new = xor i32 %elem, 475
      %changed = insertelement {ty} %v, i32 %new, {index} %j
      store {ty} %changed, ptr %q, align {align}
      ret void
    }}
    !0 = !{{!"R16"}}
    """


class VectorAccess(unittest.TestCase):
    def test_access_width(self):
        for n, align, suffix in ((2, 4, " "), (4, 4, " "), (4, 8, ".64 ")):
            im = compile_ir(rotate(n, align))
            self.assertEqual(im.sass.count("LDG.E" + suffix), n*4//align)
            self.assertEqual(im.sass.count("STG.E" + suffix), n*4//align)
            self.assertIn("SEL ", im.sass)
        bound = compile_ir(rotate(pin=", !sass.bind !0"))
        aliases = {name: reg for reg, name in bound.allocation.kernel.aliases}
        self.assertEqual(bound.allocation.bindings[aliases["v"]], 16)

    def test_volatile_stays_whole(self):
        with self.assertRaisesRegex(ValueError, "naturally aligned"):
            compile_ir(rotate(vol="volatile"))

    @GPU
    def test_guard_words_and_updates(self):
        xs = [((k + 47) * 0x998877) & 0xffffffff for k in range(520)]
        for n, align in ((2, 4), (4, 4), (4, 8), (4, 16)):
            for idx in ("i32", "i64"):
                for shared in (False, True):
                    with self.subTest(n=n, align=align, index=idx, shared=shared):
                        ir = rotate(n, align, index=idx, shared=shared)
                        im = compile_ir(ir, schedule_mode="tuned" if shared else "default")
                        expected = [0]*520
                        for t in range(128):
                            base = t*n + align//4
                            expected[base:base+n] = xs[base:base+n]
                            expected[base+n-1-t%n] = xs[base+t%n] ^ 475
                        out, original = launch(im, [bytes(2080), pack("I", xs)], block=128)
                        self.assertEqual(out, pack("I", expected))
                        self.assertEqual(original, pack("I", xs))
