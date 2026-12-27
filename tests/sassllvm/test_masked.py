"""Per-lane divergent masked access and passthrough values."""
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack


PERM = (3, 1, 2, 0)
FAMILIES = [("load", "store"), ("gather", "scatter"), ("expandload", "compressstore")]
SENTINEL = 0xabcdabcd


def masked(read, write):
    assert (read, write) in FAMILIES
    vector_ptr = read == "gather"
    ptr = "<4 x ptr>" if vector_ptr else "ptr"
    suffix = "v4p0" if vector_ptr else "p0"
    load = f"@llvm.masked.{read}.v4i32.{suffix}"
    store = f"@llvm.masked.{write}.v4i32.{suffix}"
    if read == "expandload":
        load, store = (name.removesuffix(".p0") for name in (load, store))
    vec = "<4 x i32>"
    pred = "<4 x i1>"
    perm = "<" + ", ".join(f"i32 {n}" for n in PERM) + ">"
    addresses = f"""
      %input = getelementptr i32, ptr %a, {vec} {perm}
      %output = getelementptr i32, ptr %b, {vec} {perm}
    """ if vector_ptr else ""
    return f"""
    {TID}
    declare {vec} {load}({ptr}, {pred}, {vec})
    declare void {store}({vec}, {ptr}, {pred})
    define void @masked(ptr %out, ptr %src, ptr %flags, ptr %full) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %a = getelementptr {vec}, ptr %src, i32 %t
      %b = getelementptr {vec}, ptr %out, i32 %t
      %c = getelementptr {vec}, ptr %flags, i32 %t
      %d = getelementptr {vec}, ptr %full, i32 %t
      %m = load {vec}, ptr %c, align 16
      %mask = icmp ne {vec} %m, zeroinitializer
      {addresses}
      %v = call {vec} {load}({ptr} align 4 %{"input" if vector_ptr else "a"},
                               {pred} %mask, {vec} <i32 21, i32 31, i32 41, i32 51>)
      store {vec} %v, ptr %d, align 16
      %r = add {vec} %v, <i32 1, i32 2, i32 3, i32 4>
      call void {store}({vec} %r, {ptr} align 4 %{"output" if vector_ptr else "b"}, {pred} %mask)
      ret void
    }}
    """


class MaskedAccess(unittest.TestCase):
    def test_lowering(self):
        for read, write in FAMILIES:
            with self.subTest(read=read):
                im = compile_ir(masked(read, write))
                self.assertEqual(im.sass.count("LDG.E "), 4)
                self.assertEqual(im.sass.count("STG.E "), 4)
                self.assertGreaterEqual(im.sass.count("BRA "), 8)
                im.machine.verify_schedule()

    @GPU
    def test_null_when_inactive(self):
        for read, write in FAMILIES:
            with self.subTest(read=read):
                # Neither pointer has backing storage. Speculatively
                # accessing an inactive element would fault the kernel.
                im = compile_ir(masked(read, write))
                _, result = launch(im, [0, 0, bytes(512), bytes(512)], block=32)
                self.assertEqual(result, pack("I", [21, 31, 41, 51]*32))

    @GPU
    def test_all_masks(self):
        for read, write in FAMILIES:
            for mode in ("default", "tuned"):
                with self.subTest(read=read, mode=mode):
                    im = compile_ir(masked(read, write), schedule_mode=mode)
                    data = [1000 + 77*k for k in range(512)]
                    dest = [SENTINEL]*512
                    full, mask = [], []
                    for t in range(128):
                        count = 0
                        for j in range(4):
                            active = (t >> j) & 1
                            mask.append(active)
                            pos = count if read == "expandload" else PERM[j] if read == "gather" else j
                            k = 4*t + pos
                            full.append(data[k] if active else 21+10*j)
                            if active:
                                dest[k] = data[k] + 1 + j
                                count += 1
                    args = [pack("I", [SENTINEL]*512), pack("I", data), pack("I", mask), bytes(2048)]
                    result = launch(im, args, block=128)
                    self.assertEqual(result[0], pack("I", dest))
                    self.assertEqual(result[3], pack("I", full))
                    self.assertEqual(result[1:3], args[1:3])
