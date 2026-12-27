"""SM120 stack reservation and local-memory addressing used by the allocator."""

import ctypes
import os
import struct
import unittest

from assembler import CudaModule, assemble, schedule_sass, verify_sass
from assembler.runner import _check, _cuda
from tools.cubin_reader import ELFReader, parse_eiattr


def image(frame):
    pragma = "" if frame is None else f"#pragma FRAME_SIZE({frame})"
    return assemble("#fn k() { " + pragma + " EXIT;[7:7:{}:5:1] }", arch="sm120")


class FrameTests(unittest.TestCase):
    def test_leaf_metadata(self):
        self.assertEqual(image(None), image(0))
        for frame in (0, 8, 16, 408, 1024, 4096):
            attrs = dict(parse_eiattr(ELFReader(image(frame)).section(".nv.info")))
            index, _ = struct.unpack("<II", attrs[0x2f])  # REGCOUNT
            self.assertEqual(struct.unpack("<II", attrs[0x11]), (index, frame))
            self.assertEqual(attrs[0x12], attrs[0x11])
            self.assertEqual(0x23 in attrs, frame == 0)

    def test_bad_size(self):
        for size in (4, 1 << 32):
            with self.assertRaisesRegex(ValueError, "FRAME_SIZE"):
                image(size)

    @unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
    def test_stack_relative_access(self):
        # Hold the ABI stack top in a uniform register. Touch the first
        # word/group of each frame, including beyond the default reservation.
        blocks, threads = 31, 128
        for width, frame in ((1, 8), (2, 16), (4, 16), (4, 1536), (4, 4096)):
            suffix = {1: "", 2: ".64", 4: ".128"}[width]
            group = {1: "R8", 2: "{R8,R9}", 4: "{R8,R9,R10,R11}"}[width]
            source = f"""
            #fn probe(out<8>) {{
                #pragma FRAME_SIZE({frame})
                LDCU UR0,c[0x0][0x37c];
                S2R R0,SR_TID.X;
                S2R R1,SR_CTAID.X;
                IMAD R8,R1,{threads},R0;
                LDCU.64 {{UR4,UR5}},#spec_const(SLOT_DEFAULT_CDESC);
                LDC.64 {{R2,R3}},#param(out);
                IADD3 R9,R8,1,RZ;
                IADD3 R10,R8,2,RZ;
                IADD3 R11,R8,3,RZ;
                IMAD.WIDE.U32 {{R4,R5}},R8,{width * 4},{{R2,R3}};
                STL{suffix} [UR0-{frame:#x}],{group};
                MOV R8,RZ; MOV R9,RZ; MOV R10,RZ; MOV R11,RZ;
                LDL{suffix} {group},[UR0-{frame:#x}];
                STG.E{suffix} desc[{{UR4,UR5}}][{{R4,R5}}],{group};
                EXIT;
            }}"""
            explicit = schedule_sass(source)
            verify_sass(explicit)
            mod = CudaModule(assemble(explicit, arch="sm120", strict_deps=True))
            attr = ctypes.c_int()
            # CU_FUNC_ATTRIBUTE_LOCAL_SIZE_BYTES
            _check(_cuda().cuFuncGetAttribute(ctypes.byref(attr), 3, mod.func("probe")))
            self.assertEqual(attr.value, frame)
            expected = tuple(i + j for i in range(blocks * threads) for j in range(width))
            size = len(expected) * 4
            output = mod.devmem_alloc(size)
            try:
                mod.launch("probe", grid=(blocks,), block=(threads,), args=[output])
                mod.synchronize()
                self.assertEqual(struct.unpack(f"<{len(expected)}I", mod.device_read(output, size)),
                                 expected)
            finally:
                mod.devmem_free(output)
