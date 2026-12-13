"""Separate the shared read of UTMASTG.1D from UTMACMDFLUSH on sm120.

Warp 1 overwrites 32 shared words after a delay. Warp 0 copies the same tile
via TMA. Short gaps intentionally race the writer. In the readback variant
every lane of warp 0 also reads its word with LDS and waits before commit.
"""
import argparse
import csv
import ctypes
from itertools import product
from pathlib import Path
from statistics import median
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import assemble, CudaModule
from tools.tma_helper import cuTensorMapEncodeTiled


def source(gap, defer, eg, readback):
    delay = " NOP;[7:7:{}:10:0]\n" * 160
    bar = "BAR.SYNC" + (".DEFER_BLOCKING" if defer else "")
    # R10 = tid * 4. Warp 1 writes [0x400,0x480) via +0x380, and warp 0
    # reads [0x400,0x480) via +0x400. SB4 gates the clock before commit.
    check = """ @P0 LDS R14, [R10+0x400];[4:7:{}:8:0]
 CS2R {R18,R19}, SR_CLOCKLO;[7:7:{4}:8:0]
""" if readback else ""
    return """#fn tmabar(out<8>, desc<8>) {
 #pragma SHARED(4096)
 LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
 LDC.64 {R6,R7}, #param(out);[1:7:{}:1:0]
 LDCU.64 {UR16,UR17}, #param(desc);[3:7:{}:1:0]
 S2R R2, SR_TID.X;[2:7:{}:1:0]
 MOV R3, 1;[7:7:{}:5:0]
 MOV R14, RZ;[7:7:{}:5:0]
 MOV R18, RZ;[7:7:{}:5:0]
 IMAD.WIDE.U32 {R8,R9}, R2, 0x10, {R6,R7};[7:7:{0,1,2}:6:0]
 IMAD R10, R2, 4, RZ;[7:7:{}:6:0]
 ISETP.LT.AND P0, PT, R2, 32, PT;[7:7:{}:13:1]
 VOTEU.ANY UP0, P0;[7:7:{}:8:0]
 UMOV UR8, 0x400;[7:7:{}:8:0]
 UMOV UR9, 0;[7:7:{}:8:0]
 UTMACCTL.PF [UR16];[7:3:{3}:8:0]
 @!P0 STS [R10+0x380], RZ;[7:0:{}:5:0]
 MEMBAR.ALL.CTA;[7:7:{0}:6:0]
 FENCE.VIEW.ASYNC.S;[1:7:{}:2:0]
 BAR.SYNC 0x0;[7:7:{1,3}:6:0]
 @P0 BRA #label(test);[7:7:{}:6:0]
""" + delay + """
 STS [R10+0x380], R3;[7:0:{}:5:0]
 #def_label(test)
 MEMBAR.ALL.CTA;[7:7:{0}:6:0]
 FENCE.VIEW.ASYNC.S;[1:7:{}:2:0]
 CS2R {R12,R13}, SR_CLOCKLO;[7:7:{1}:5:0]
""" + f" {bar} 0x1;[7:7:{{}}:{gap}:{eg}]\n" + """
 @UP0 UTMASTG.1D [UR8], [UR16];[7:2:{}:10:0]
 CS2R {R16,R17}, SR_CLOCKLO;[7:7:{}:10:0]
""" + check + """
 UTMACMDFLUSH;[7:0:{}:8:0]
 CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:8:0]
 DEPBAR.LE SB0, 0x0;[7:7:{}:6:1]
 MOV R13, R16;[7:7:{}:5:0]
 MOV R15, R18;[7:7:{}:6:0]
 STG.E.128 desc[{UR4,UR5}][{R8,R9}], {R12,R13,R14,R15};[7:3:{2}:5:0]
 STG.E desc[{UR4,UR5}][{R8,R9}+0x400], R20;[7:3:{}:5:0]
 EXIT;[7:7:{3}:5:0]
}"""


def measure(gap, defer, eg, readback, repeats):
    module = CudaModule(assemble(source(gap, defer, eg, readback), strict_deps=True))
    out, data, desc = (module.devmem_alloc(n) for n in (2048, 128, 128))
    times = []
    old_tiles = mixed = new_lds = early_store = early_flush = 0
    try:
        tensor = ctypes.create_string_buffer(128)
        if cuTensorMapEncodeTiled(tensor, 0, 1, data, [128], [], [128], [1]):
            raise ValueError("failed to encode the 128-byte 1D tile")
        module.device_write(desc, tensor.raw)
        for _ in range(repeats):
            module.device_write(data, b"\xff" * 128)
            module.launch("tmabar", block=(64,), args=[out, desc], shared_mem=4096)
            module.synchronize()
            clocks = module.device_read(out, 2048)
            start, store, _, checked = struct.unpack_from("<4I", clocks)
            late, = struct.unpack_from("<I", clocks, 512)
            flush, = struct.unpack_from("<I", clocks, 1024)
            row = tuple((t - start) & 0xffffffff for t in (late, store, checked, flush))
            times.append(row)
            early_store += row[1] < row[0]
            early_flush += row[3] < row[0]
            if readback:
                values = struct.unpack_from("<" + "8xI4x" * 32, clocks)
                if set(values) - {0, 1}:
                    raise ValueError(f"unexpected LDS values {values}")
                new_lds += all(values)
            tile = struct.unpack("<32I", module.device_read(data, 128))
            if set(tile) - {0, 1}:
                raise ValueError(f"incomplete or corrupt TMA tile {tile}")
            old_tiles += not any(tile)
            mixed += 0 < sum(tile) < 32
    finally:
        for ptr in (out, data, desc):
            module.devmem_free(ptr)
    arrival, store, checked, flush = map(median, zip(*times))
    return (arrival, store, checked if readback else "-", flush, early_store, early_flush,
            new_lds if readback else "-", old_tiles, mixed, repeats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=64)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("defer", "gap", "eg", "readback", "warp1_before", "after_store",
                     "after_lds", "after_flush", "early_store_clock", "early_flush_clock",
                     "new_lds_tiles", "old_tma_tiles", "mixed_tma_tiles", "samples"))
    for d, gap, eg, check in product(range(2), (1, 4, 5, 6, 10), range(2), range(2)):
        writer.writerow((d, gap, eg, check, *measure(gap, d, eg, check, args.repeats)))
