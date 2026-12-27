"""sm_120 async group binding and register/shared matrix fragments."""
import random
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, TID, launch, pack
from test_tensor import encode

STAGED = (EXAMPLES / "staged_mma.ll").read_text()
WIDE = 'target datalayout = "e-p:64:64-i64:64-p3:64:64"\n'


def copy_kernel(size, mask="", cache="ca"):
    ty = {4: "i32", 8: "<2 x i32>", 16: "<4 x i32>"}[size]
    cp = f"llvm.nvvm.cp.async.{cache}.shared.global.{size}"
    cp += ".s" if mask else ""
    arg = ", i32" if mask else ""
    src = ", i32 %size" if mask else ""
    return f"""
    {TID}
    declare void @{cp}(ptr addrspace(3), ptr addrspace(1){arg})
    declare void @llvm.nvvm.cp.async.wait.all()
    @tile = internal addrspace(3) global [32 x {ty}] undef, align 16
    define void @copy(ptr %out, ptr addrspace(1) %src) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %i = zext i32 %t to i64
      %p = getelementptr {ty}, ptr addrspace(3) @tile, i32 %t
      %s = getelementptr {ty}, ptr addrspace(1) %src, i64 %i
      %o = getelementptr {ty}, ptr %out, i64 %i
      %enabled = icmp ult i32 %t, 19
      {mask}
      call void @{cp}(ptr addrspace(3) %p, ptr addrspace(1) %s{src})
      call void @llvm.nvvm.cp.async.wait.all()
      %value = load {ty}, ptr addrspace(3) %p, align {size}
      store {ty} %value, ptr %o, align {size}
      ret void
    }}
    """


def matrix_kernel(count, read_t, write_t):
    suffix = f"sync.aligned.m8n8.x{count}"
    ld = f"llvm.nvvm.ldmatrix.{suffix}" + (".trans" if read_t else "") + ".b16.p3"
    st = f"llvm.nvvm.stmatrix.{suffix}" + (".trans" if write_t else "") + ".b16.p3"
    fields = ", ".join(["i32"] * count)
    ty = "i32" if count == 1 else "{" + fields + "}"
    unpack = "" if count == 1 else "\n".join(
        f"%v{i} = extractvalue {ty} %fragment, {i}" for i in range(count))
    args = "i32 %fragment" if count == 1 else ", ".join(f"i32 %v{i}" for i in range(count))
    return f"""
    {TID}
    @tile = internal addrspace(3) global [32 x <4 x i32>] undef, align 16
    @dest = internal addrspace(3) global [32 x <4 x i32>] undef, align 16
    declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
    declare {ty} @{ld}(ptr addrspace(3))
    declare void @{st}(ptr addrspace(3), {fields})
    define void @transfer(ptr %out, ptr %src) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %i = zext i32 %t to i64
      %s = getelementptr <4 x i32>, ptr %src, i64 %i
      %o = getelementptr <4 x i32>, ptr %out, i64 %i
      %p = getelementptr <4 x i32>, ptr addrspace(3) @tile, i32 %t
      %q = getelementptr <4 x i32>, ptr addrspace(3) @dest, i32 %t
      %data = load <4 x i32>, ptr %s, align 16
      store <4 x i32> zeroinitializer, ptr addrspace(3) %q, align 16
      store <4 x i32> %data, ptr addrspace(3) %p, align 16
      call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
      %fragment = call {ty} @{ld}(ptr addrspace(3) %p)
      {unpack}
      call void @{st}(ptr addrspace(3) %q, {args})
      call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)
      %result = load <4 x i32>, ptr addrspace(3) %q, align 16
      store <4 x i32> %result, ptr %o, align 16
      ret void
    }}
    """


def offset_source(words, masked=False):
    mask = "%size = select i1 %enabled, i32 4, i32 0" if masked else ""
    ir = copy_kernel(4, mask)
    # The dynamic index and constant displacement cancel on all 32 lanes.
    return ir.replace("%s = getelementptr i32, ptr addrspace(1) %src, i64 %i", f"""
      %dynamic = sub i32 %t, {words}
      %s_base = getelementptr i32, ptr addrspace(1) %src, i32 %dynamic
      %s = getelementptr i32, ptr addrspace(1) %s_base, i64 {words}""")


class Async(unittest.TestCase):
    def test_displacements(self):
        for prefix in ("", WIDE):
            for n in (-513, -512, 511, 512):
                with self.subTest(prefix=prefix, words=n):
                    im = compile_ir(prefix + offset_source(n))
                    copy = next(s for s in im.sass.splitlines() if "LDGSTS." in s)
                    self.assertIn("+0x400]", copy)
                    disp = f"{n*4:+#x}" if -512 <= n <= 511 else ""
                    self.assertIn("}" + disp + "];", copy)
            im = compile_ir(prefix + matrix_kernel(4, True, False))
            self.assertRegex(im.sass, r"LDSM.*\+0x400\]")
            self.assertRegex(im.sass, r"STSM.*\+0x600\]")

    @GPU
    def test_signed_copy_displacement(self):
        data = pack("I", range(32))
        for masked in (True, False):
            for n in (-513, -512, 511, 512):
                with self.subTest(masked=masked, words=n):
                    im = compile_ir(WIDE + offset_source(n, masked), schedule_mode="tuned")
                    want = data[:76] + bytes(52) if masked else data
                    self.assertEqual(launch(im, [bytes(128), data], block=32)[0], want)


    def test_counter_binding(self):
        for mode in ("default", "tuned"):
            img = compile_ir(STAGED, schedule_mode=mode)
            stream, = img.machine.scoreboard_streams
            self.assertEqual(len(stream.claims), 2)
            self.assertEqual(len(stream.waits), 2)
            inst = img.machine.instructions
            claims = [inst[i].controls[field] for i, field in stream.claims]
            self.assertEqual(claims, [inst[i].slots["sbidx"] for i in stream.waits])
            self.assertEqual([inst[i].slots["cnt"] for i in stream.waits], [1, 0])
            self.assertIn("LDGSTS.E.BYPASS.128", img.sass)
            self.assertIn("LDSM.16.MT88.2", img.sass)
            self.assertIn("HMMA.16816.F32.BF16", img.sass)
            img.machine.verify_schedule()

    def test_threshold_rebinding(self):
        import assembler
        from sassllvm.render import attach_controls
        src = "LDGDEPBAR;\nDEPBAR.LE SB0, 0x1;\n"
        moved = assembler.import_sass(src.replace("SB0", "SB3")).schedule()
        self.assertIn("DEPBAR.LE SB3, 0x1;", attach_controls(src, moved))

    def test_rejections(self):
        cases = [
            (STAGED.replace("wait.group(i32 1)", "wait.group(i32 8)"), "0..7"),
            (STAGED.replace("wait.group(i32 1)", "wait.group(i32 -1)"), "0..7"),
            (copy_kernel(4, "%size = select i1 %enabled, i32 1, i32 0"), "full copy size"),
            (copy_kernel(16, "%size = add i32 %t, 0"), "full copy size"),
            (matrix_kernel(1, False, False).replace(".b16.p3(ptr addrspace(3))",
                                                       ".b16.p0(ptr)").replace(
                ".b16.p3(ptr addrspace(3) %p)", ".b16.p0(ptr %s)"), "address space 3"),
        ]
        for text, msg in cases:
            with self.subTest(msg=msg), self.assertRaisesRegex(ValueError, msg):
                select_ir(text)

    @GPU
    def test_copy_masks(self):
        for size, cache in ((4, "ca"), (8, "ca"), (16, "ca"), (16, "cg")):
            data = bytes(i % 255 + 1 for i in range(32*size))
            split = 19*size
            for args, want in [
                ("", data),
                (f"{size}, i32 0", data[:split] + bytes(len(data)-split)),
                (f"0, i32 {size}", bytes(split) + data[split:]),
            ]:
                sel = "%size = select i1 %enabled, i32 " + args if args else ""
                ir = copy_kernel(size, sel, cache)
                for mode in ("default", "tuned"):
                    with self.subTest(mode=mode, size=size, cache=cache, args=args):
                        image = compile_ir(ir, schedule_mode=mode)
                        self.assertEqual(".ZFILL" in image.sass, bool(args))
                        out = launch(image, [bytes(len(data)), data], block=32)[0]
                        self.assertEqual(out, want)

    @GPU
    def test_matrix_transpose(self):
        data = pack("H", range(256))
        for n in (1, 2, 4):
            for ld, st in ((False, False), (True, False), (False, True), (True, True)):
                ir = matrix_kernel(n, ld, st)
                values = [64*m + (8*j+i if ld != st else 8*i+j)
                          for m in range(n) for i in range(8) for j in range(8)]
                ref = pack("H", values) + bytes(128*(4-n))
                for mode in ("default", "tuned"):
                    with self.subTest(count=n, read=ld, write=st, mode=mode):
                        image = compile_ir(ir, schedule_mode=mode)
                        out = launch(image, [bytes(512), data], block=32)[0]
                        self.assertEqual(out, ref)

    @GPU
    def test_staged_mma(self):
        rng = random.Random(42)
        n = 97
        a = [rng.randrange(-3, 4) for _ in range(n*256)]
        b = [rng.randrange(-3, 4) for _ in range(n*128)]
        ref = pack("f", [sum(a[t*256 + i*16 + k] * b[t*128 + k*8 + j] for k in range(16))
                         for t in range(n) for i in range(16) for j in range(8)])
        ab, bb = [b"".join(encode(x, "bf16") for x in values) for values in (a, b)]
        for mode in ("default", "tuned"):
            for prefix in ("", WIDE):
                with self.subTest(mode=mode, layout=prefix):
                    image = compile_ir(prefix + STAGED, schedule_mode=mode)
                    out = launch(image, [bytes(n*512), ab, bb], block=32, grid=n)[0]
                    self.assertEqual(out, ref)


if __name__ == "__main__":
    unittest.main()
