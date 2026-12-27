"""Atomic ordering, read/modify/write forms, and sm_120 contention tests."""
import struct
import unittest

from sassllvm import compile_ir, select_ir
from test_codegen_gpu import EXAMPLES, GPU, TID, launch, pack

CTA = "declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()"
BAR = "declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)"
SYNC = "call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)"


def operation(op, w, *, shared=False, wide_addr=False, ftz=False):
    ty = ("float" if w == 32 else "double") if op == "fadd" else f"i{w}"
    layout = 'target datalayout = "e-p:64:64-p3:64:64-i64:64"' if wide_addr else ""
    heap = f"@cell = internal addrspace(3) global {ty} undef, align 8" if shared else ""
    space = "ptr addrspace(3) @cell" if shared else "ptr %addr"
    attrs = "denormal_fpenv(float: preservesign)" if ftz else ""
    init = f"""
      %v = load {ty}, ptr %addr, align {w//8}
      store {ty} %v, {space}, align {w//8}
      {SYNC}
    """ if shared else ""
    done = f"""
      {SYNC}
      %after = load {ty}, {space}, align {w//8}
      store {ty} %after, ptr %addr, align {w//8}
    """ if shared else ""
    return f"""
    {layout}
    {heap}
    {BAR}
    define void @test(ptr %out, ptr %addr, {ty} %a) {attrs} {{
      {init}
      %x = atomicrmw {op} {space}, {ty} %a monotonic
      store {ty} %x, ptr %out, align {w//8}
      {done}
      ret void
    }}
    """


def contest(w, *, shared, cas, scope="gpu", order="monotonic"):
    ty, size = f"i{w}", w//8
    heap = f"@cell = internal addrspace(3) global {ty} undef, align 8" if shared else ""
    space = "ptr addrspace(3) @cell" if shared else "ptr addrspace(1) %addr"
    init = f"""
      %first = icmp eq i32 %tid, 0
      br i1 %first, label %init, label %all
    init:
      store {ty} 0, {space}, align 8
      br label %all
    all:
      {SYNC}
    """ if shared else ""
    value = "%id" if w == 32 else "%wide"
    convert = "" if w == 32 else "%wide = zext i32 %id to i64"
    op = f"""
      %pair = cmpxchg {space}, {ty} 0, {ty} {value} syncscope("{scope}") {order} monotonic
      %old = extractvalue {{ {ty}, i1 }} %pair, 0
      %success = extractvalue {{ {ty}, i1 }} %pair, 1
      %bit = zext i1 %success to {ty}
      %flag = getelementptr {ty}, ptr %out, i64 128
      %flagp = getelementptr {ty}, ptr %flag, i32 %tid
      store {ty} %bit, ptr %flagp, align {size}
    """ if cas else f'%old = atomicrmw add {space}, {ty} 1 syncscope("{scope}") {order}'
    finish = f"""
      {SYNC}
      br i1 %first, label %write, label %exit
    write:
      %last = load {ty}, {space}, align 8
      store {ty} %last, ptr addrspace(1) %addr, align {size}
      br label %exit
    exit:
    """ if shared else ""
    return f"""
    {heap}
    {TID}
    {BAR}
    define void @contest(ptr %out, ptr addrspace(1) %addr) {{
    entry:
      %tid = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %id = add i32 %tid, 1
      {convert}
      {init}
      {op}
      %d = getelementptr {ty}, ptr %out, i32 %tid
      store {ty} %old, ptr %d, align {size}
      {finish}
      ret void
    }}
    """


class Atomic(unittest.TestCase):
    def test_fences_and_scopes(self):
        for name, scope, access in (("cta", "CTA", "SM"), ("cluster", "GPU", "GPU"),
                                    ("gpu", "GPU", "GPU"), ("sys", "SYS", "SYS")):
            ir = f"""define void @k(ptr %dst, ptr %src) {{
              %x = load atomic i64, ptr %src syncscope("{name}") acquire, align 8
              fence syncscope("{name}") seq_cst
              store atomic i64 %x, ptr %dst syncscope("{name}") release, align 8
              ret void
            }}"""
            selected = select_ir(ir)
            fences = [i for i in selected.instructions if i.effect == "fence"]
            self.assertEqual(len(fences), 3)
            code = compile_ir(ir).sass
            self.assertEqual(code.count(f"MEMBAR.ALL.{scope}"), 2)
            self.assertEqual(code.count(f"MEMBAR.SC.{scope}"), 1)
            self.assertEqual(code.count("CGAERRBAR"), 0 if scope == "CTA" else 3)
            self.assertEqual(code.count(f".STRONG.{access}"), 2)
            self.assertLess(code.index("LDG.E"), code.index("MEMBAR.ALL"))
            self.assertGreater(code.index("STG.E"), code.rindex("MEMBAR.ALL"))
        default = compile_ir(operation("max", 64)).sass
        self.assertIn("ATOMG.E.MAX.S64.STRONG.SYS", default)
        self.assertNotIn("MEMBAR", default)

    def test_reject_out_of_domain(self):
        for ir, error in [
            (operation("and", 64, shared=True), "shared atomic"),
            (operation("fadd", 32, shared=True), "shared atomic"),
            (operation("add", 32).replace("monotonic", 'syncscope("typo") monotonic'), "scope"),
            (operation("add", 64).replace("monotonic", "monotonic, align 4"), "naturally aligned"),
        ]:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                compile_ir(ir)

    @GPU
    def test_integer_rmw(self):
        for shared in (True, False):
            for w in (32, 64):
                mask = (1 << w)-1
                start = mask-1
                ops = {"add": 3, "sub": start-5, "xchg": 5}
                if not (shared and w == 64):
                    ops.update({"and": 4, "or": mask, "xor": start ^ 5, "max": 5,
                                "min": start, "umax": start, "umin": 5})
                if w == 32:
                    ops.update({"uinc_wrap": 0, "udec_wrap": 5})
                for op, expect in ops.items():
                    with self.subTest(shared=shared, bits=w, op=op):
                        ir = operation(op, w, shared=shared, wide_addr=op in ("min", "add"))
                        image = compile_ir(ir, schedule_mode="tuned")
                        init = start.to_bytes(w//8, "little")
                        old, new = launch(image, [bytes(w//8), init, 5])
                        self.assertEqual(old, init)
                        self.assertEqual(new, expect.to_bytes(w//8, "little"))

    @GPU
    def test_denormals(self):
        for w, ftz in ((32, False), (32, True), (64, False)):
            with self.subTest(bits=w, ftz=ftz):
                image = compile_ir(operation("fadd", w, ftz=ftz))
                tiny = (1).to_bytes(w//8, "little")
                old, new = launch(image, [bytes(w//8), tiny, 1])
                self.assertEqual(old, tiny)
                self.assertEqual(new, (0 if ftz else 2).to_bytes(w//8, "little"))

    @GPU
    def test_contention(self):
        for shared in (True, False):
            for w, fmt in ((32, "I"), (64, "Q")):
                for cas in (True, False):
                    with self.subTest(shared=shared, bits=w, cas=cas):
                        ir = contest(w, shared=shared, cas=cas, scope="cta" if shared else "gpu",
                                     order="acq_rel" if cas else "monotonic")
                        im = compile_ir(ir, schedule_mode="tuned")
                        results, cell = launch(im, [bytes(256*(w//8)), bytes(w//8)], block=128)
                        words = struct.unpack(f"<256{fmt}", results)
                        old, success = words[:128], words[128:]
                        winner = int.from_bytes(cell, "little")
                        if cas:
                            self.assertIn(winner, range(1, 129))
                            self.assertEqual(sum(success), 1)
                            self.assertEqual(success[winner-1], 1)
                            self.assertEqual(old, tuple(0 if s else winner for s in success))
                        else:
                            self.assertEqual(winner, 128)
                            self.assertEqual(sorted(old), list(range(128)))

    @GPU
    def test_release_acquire(self):
        ir = (EXAMPLES / "publish.ll").read_text()
        count = 257
        for order, mode in (("release", "tuned"), ("seq_cst", "default")):
            text = ir if order == "release" else ir.replace("release", order).replace("acquire", order)
            image = compile_ir(text, schedule_mode=mode)
            # Distinguish a bounded poll timeout (0) from stale data (0xdeadbeef).
            out, flags, src = launch(image, [bytes(4*count), bytes(4*count),
                                             pack("I", [0xdeadbeef]*count)],
                                      grid=count, block=64)
            self.assertEqual(src, pack("I", range(100, 100+count)))
            self.assertEqual(flags, pack("I", [1]*count))
            observed = struct.unpack(f"<{count}I", out)
            self.assertTrue(any(observed))
            for i, v in enumerate(observed):
                self.assertIn(v, (0, 100+i))
