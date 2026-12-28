"""Fixed local objects and allocator-managed spill slots share one ABI frame."""

from dataclasses import replace
from itertools import product
import struct
import unittest

from sassllvm.allocation import AllocationError, LiveConflict, RegisterPressureError, allocate
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import compile_kernel
from test_allocation_reuse import FIRST, constants
from test_allocation_rewrite import pressure, slot_pair
from tools.cubin_reader import ELFReader, parse_eiattr


LIMIT = 512 * 1024


def private():
    # The two private accesses span the allocator's spill sequence. Keep
    # their base live across that sequence to exercise distinct URs.
    k = pressure()
    regs = k.regs | {"frame.sp": Reg("UR"), "seed": Reg(), "saved": Reg()}
    ops = (
        Inst("top", "LDCU $0,c[0x0][0x37c]", ("frame.sp",), origin="private stack top"),
        Inst("seed", "MOV32I $0,0xdecaf", ("seed",)),
        Inst("save", "STL [$0-0x18],$1", (), ("frame.sp", "seed"),
             "store", origin="LOCAL_STORE32"),
        *k.instructions[:-1],
        Inst("restore", "LDL $0,[$1-0x18]", ("saved",), ("frame.sp",),
             "load", origin="LOCAL_LOAD32"),
        Inst("observe", "MOV RZ,$0", uses=("saved",)),
        k.instructions[-1],
    )
    return replace(k, regs=regs, blocks=(Block("entry", ops),), private_bytes=24)


def force_slots(*widths, size=24):
    regs = {"fill": Reg("R", 4)}
    regs.update({f"v{i}": Reg("R", width) for i, width in enumerate(widths)})

    def define(v):
        init = "; ".join(f"MOV32I ${{0:{i}}},{i + 1}" for i in range(regs[v].width))
        return Inst(v, init, (v,))

    values = tuple(f"v{i}" for i in range(len(widths)))
    ops = (*(define(v) for v in values), define("fill"),
           *(Inst("read." + v, "MOV RZ,${0:0}", uses=(v,)) for v in values),
           Inst("end", "EXIT", effect="branch"))
    return Kernel("slots", (), regs, (Block("entry", ops),),
                  pins=(("fill", 0),), private_bytes=size)


class PrivateObjects(unittest.TestCase):
    def check_frame(self, image, expected):
        self.assertEqual(image.allocation.frame_size, expected)
        self.assertIn(f"#pragma FRAME_SIZE({expected})", image.sass)
        attrs = dict(parse_eiattr(ELFReader(image.cubin).section(".nv.info")))
        for tag in (0x11, 0x12):
            self.assertEqual(struct.unpack("<II", attrs[tag])[1], expected)

    def test_fixed_area_remains_after_rematerialization(self):
        k = private()
        self.check_frame(compile_kernel(k), 24)
        a = compile_kernel(k, max_regs=2, rematerialize=True, spill=True)
        self.assertEqual(a.allocation.rematerialized, ("x",))
        self.assertEqual(a.allocation.spills, {})
        self.check_frame(a, 24)
        self.assertNotIn("spill.sp", a.allocation.bindings)

    def test_both_bases_and_private_traffic(self):
        for mode in ("default", "tuned"):
            image = compile_kernel(private(), max_regs=2, pins={"a": 0, "b": 1},
                                   schedule_mode=mode, spill=True)
            self.check_frame(image, 32)
            a = image.allocation
            self.assertEqual(a.kernel.private_bytes, 24)
            self.assertEqual(a.spills, {"x": -28})
            self.assertNotEqual(a.bindings["frame.sp"], a.bindings["spill.sp"])
            self.assertEqual(image.sass.count("-0x18]"), 2)
            self.assertEqual(image.sass.count("-0x1c]"), 2)

    def test_absolute_alignment_and_holes(self):
        for widths, offsets, frame in (
            ((1,), (-28,), 32), ((2,), (-32,), 32), ((4,), (-48,), 48),
            ((4, 2), (-48, -32), 48), ((2, 4), (-32, -48), 48),
        ):
            with self.subTest(widths=widths):
                image = compile_kernel(force_slots(*widths), max_regs=4, spill=True)
                self.check_frame(image, frame)
                self.assertEqual(image.allocation.spills, {f"v{i}": d for i, d in enumerate(offsets)})

    def test_share_top_on_uniform_pressure_only(self):
        k = private()
        options = dict(max_regs=2, spill=True, reserved={"UR": tuple(range(1, 80))})
        image = compile_kernel(k, **options)
        self.assertEqual(image.sass.count("0x37c]"), 1)
        self.assertNotIn("spill.sp", image.allocation.bindings)
        top, seed, save, first, *tail = k.instructions
        # Store x before the private base exists. Its reload uses the later base.
        entry = Block("entry", (first, top, seed, save), ("later",))
        later = Block("later", tuple(tail))
        image = compile_kernel(replace(k, blocks=(entry, later)), **options)
        a = image.allocation
        self.assertEqual(a.bindings["frame.sp"], a.bindings["spill.sp"])
        self.assertEqual(image.sass.count("0x37c]"), 2)
        for inst in a.kernel.blocks[1].instructions:
            self.assertNotIn("spill.sp", inst.uses)
        for variant in (replace(top, origin=""), replace(top, text="UMOV $0,URZ")):
            block = replace(entry, instructions=(first, variant, seed, save))
            with self.assertRaisesRegex(RegisterPressureError, "UR pressure"):
                allocate(replace(k, blocks=(block, later)), **options)

    def test_extended_private_base_live_through_inline(self):
        k = private()
        # End the original private lifetime before the first split.
        top, seed, save, *body, restore, observe, end = k.instructions
        clobber = Inst("clobber", "UMOV $0,URZ", ("manual",), effect="inline")
        ops = (top, seed, save, restore, observe, *body[:-2], clobber, *body[-2:], end)
        k = replace(k, regs=k.regs | {"manual": Reg("UR")}, blocks=(Block("entry", ops),))
        with self.assertRaisesRegex(LiveConflict, "clobber.*frame.sp"):
            allocate(k, max_regs=2, spill=True, pins={"frame.sp": 0, "manual": 0},
                     reserved={"UR": tuple(range(1, 80))})
        a = compile_kernel(k, max_regs=2, spill=True, pins={"frame.sp": 0, "manual": 1},
                           reserved={"UR": tuple(range(2, 80))}).allocation
        self.assertNotIn("spill.sp", a.bindings)
        self.assertEqual(a.bindings["manual"], 1)
        self.assertEqual(a.bindings["frame.sp"], 0)

    def test_repacking_preserves_prefix(self):
        for late in (False, True):
            a = allocate(replace(slot_pair(late), private_bytes=24), max_regs=4, spill=True)
            self.assertEqual(a.frame_size, 40 if late else 32)
            self.assertEqual(set(a.spills.values()), {-32, -40} if late else {-32})

    def test_reuse_retry_preserves_prefix(self):
        k = replace(constants("abcbacba"), private_bytes=24)
        image = compile_kernel(k, required_reuse=FIRST, max_regs=2, spill=True)
        self.check_frame(image, 32)
        self.assertEqual(set(image.allocation.spills.values()), {-28, -32})
        self.assertIn("Rb", image.machine.instructions[image.ids.index("use0")].reuse_slots)

    def test_limits_and_padding(self):
        for size in (-8, 1, 4, 12, LIMIT + 8, 8.0, False):
            with self.subTest(size=size), self.assertRaisesRegex(AllocationError, "private_bytes"):
                allocate(replace(pressure(), private_bytes=size))
        self.assertEqual(allocate(replace(pressure(), private_bytes=LIMIT)).frame_size, LIMIT)
        a = allocate(force_slots(1, size=LIMIT-8), max_regs=4, spill=True)
        self.assertEqual(a.frame_size, LIMIT)
        with self.assertRaisesRegex(AllocationError, "exceeding 512 KiB"):
            allocate(force_slots(4, size=LIMIT-8), max_regs=4, spill=True)
        with self.assertRaisesRegex(AllocationError, "exceeding 512 KiB"):
            allocate(force_slots(1, size=LIMIT), max_regs=4, spill=True)

    def test_ownership(self):
        for spill, opcode in product((False, True), ("LDL", "STL.64", "LD", "ST", "GETLMEMBASE",
                                                  "SETLMEMBASE", "CALL", "RET")):
            with self.subTest(opcode=opcode, spill=spill):
                op = Inst("manual", f"NOP; @!P0 {opcode} RZ", effect="inline")
                k = replace(pressure(extra=(op,)), private_bytes=24)
                with self.assertRaisesRegex(AllocationError, "manual.*local frame"):
                    allocate(k, max_regs=2 if spill else 16, spill=spill)
        for effect, origin in (("inline", "LOCAL_LOAD"), ("load", "LOCAL_STORE"), ("load", "")):
            op = Inst("manual", "LDL RZ,[RZ]", effect=effect, origin=origin)
            with self.assertRaisesRegex(AllocationError, "manual.*LDL"):
                allocate(replace(pressure(extra=(op,)), private_bytes=24))
        with self.assertRaisesRegex(AllocationError, "save.*spill frame"):
            allocate(replace(private(), private_bytes=0), max_regs=2, spill=True)
