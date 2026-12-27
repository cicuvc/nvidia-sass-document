"""Lane masks, resident slot IDs, and non-rematerializable time reads."""
import struct
import unittest

from sassllvm import compile_ir
from test_codegen_gpu import GPU, TID, launch, pack

TIMES = ("clock", "globaltimer.lo", "clock64", "globaltimer", "readcyclecounter")
MASKS = ("eq", "le", "lt", "ge", "gt")


def observe(reg):
    intrinsic = "llvm.readcyclecounter" if reg == "readcyclecounter" else (
        "llvm.nvvm.read.ptx.sreg." + reg)
    bits = 64 if reg in TIMES[2:] else 32
    return f"""
    {TID}
    declare i{bits} @{intrinsic}()
    define void @k(ptr %out) {{
      %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
      %d = getelementptr i{bits}, ptr %out, i32 %t
      %x = call i{bits} @{intrinsic}()
      store i{bits} %x, ptr %d, align {bits//8}
      ret void
    }}"""


def timed(reg):
    bits = 64 if reg in TIMES[2:] else 32
    read = "call i" + str(bits) + " @" + (
        "llvm.readcyclecounter" if reg == "readcyclecounter" else
        "llvm.nvvm.read.ptx.sreg." + reg) + "()"
    # Distinct opaque issues keep both snapshots at different times even
    # for the coarser global timer.
    gap = "NOP; " * 192
    return observe(reg).replace("%x = " + read, f"""
      %a = {read}
      call void asm sideeffect "{gap}", ""()
      %b = {read}
      %x = sub i{bits} %b, %a""")


class SpecialRegisters(unittest.TestCase):
    def test_direct_selection(self):
        for cond in MASKS:
            sass = compile_ir(observe("lanemask." + cond)).sass
            self.assertIn(f"SR_{cond.upper()}MASK", sass)
        self.assertIn("0x20", compile_ir(observe("warpsize")).sass)
        for reg in TIMES + ("smid", "warpid"):
            with self.subTest(reg=reg):
                image = compile_ir(observe(reg))
                reads = [i for i in image.allocation.kernel.instructions
                         if i.origin.startswith("OBSERVE")]
                self.assertEqual(len(reads), 1)
                self.assertEqual(reads[0].effect, "fence")
                self.assertFalse(reads[0].remat)

    def test_timer_boundaries(self):
        for reg in TIMES:
            with self.subTest(reg=reg):
                img = compile_ir(timed(reg))
                self.assertEqual(img.sass.count("CS2R"), 2)
                self.assertLess(img.sass.index("CS2R"), img.sass.index("NOP"))
                self.assertLess(img.sass.rindex("NOP"), img.sass.rindex("CS2R"))

    @GPU
    def test_lane_masks(self):
        for reg in ("warpsize", "laneid") + tuple("lanemask." + s for s in MASKS):
            mask = []
            for t in range(197):
                n = t % 32
                bit = 1 << n
                mask.append({"warpsize": 32, "laneid": n, "lanemask.eq": bit,
                             "lanemask.le": (bit << 1)-1, "lanemask.lt": bit-1,
                             "lanemask.ge": -bit, "lanemask.gt": -(bit << 1)}[reg]
                            & 0xffffffff)
            for mode in ("default", "tuned"):
                with self.subTest(reg=reg, mode=mode):
                    img = compile_ir(observe(reg), schedule_mode=mode)
                    self.assertEqual(launch(img, [bytes(197*4)], block=197)[0], pack("I", mask))

    @GPU
    def test_warp_slots(self):
        def run(reg):
            return struct.unpack("<512I",
                                 launch(compile_ir(observe(reg)), [bytes(2048)], block=512)[0])

        self.assertEqual(len(set(run("smid"))), 1)
        counts = set(run("nwarpid"))
        self.assertEqual(len(counts), 1)
        limit = counts.pop()
        slots = run("warpid")
        self.assertLess(max(slots), limit)
        self.assertEqual(len(set(slots)), 16)
        for start in range(0, 512, 32):
            self.assertEqual(len(set(slots[start:start+32])), 1)

    @GPU
    def test_elapsed(self):
        for reg in TIMES:
            wide = reg in TIMES[2:]
            for mode in ("default", "tuned"):
                with self.subTest(reg=reg, mode=mode):
                    img = compile_ir(timed(reg), schedule_mode=mode)
                    data = launch(img, [bytes(64 * (8 if wide else 4))], block=64)[0]
                    values = struct.unpack("<64" + ("Q" if wide else "I"), data)
                    self.assertGreater(min(values), 0)
                    self.assertLess(max(values), 1 << 31)


if __name__ == "__main__":
    unittest.main()
