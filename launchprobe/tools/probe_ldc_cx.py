#!/usr/bin/env python3
"""sm_120 bindless constant loads. Ordinary CUDA launch, two private input buffers."""
import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble

SOURCE = """
#fn read_cx(out<8>, handle<8>, other<8>) {
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
    LDC.64 {R2,R3}, #param(out);[1:7:{}:1:0]
    LDCU.64 {UR6,UR7}, #param(handle);[2:7:{}:1:0]
    LDCU.64 {UR12,UR13}, #param(other);[4:7:{}:1:0]
    S2R R4, SR_TID.X;[3:7:{}:5:1]
    IMAD.WIDE.U32 {R8,R9}, R4, 0x10, {R2,R3};[7:7:{1,3}:8:1]
    IMAD R5, R4, 0x4, RZ;[7:7:{}:8:1]
    UMOV UR8, 0x10;[7:7:{}:8:1]
    LDC R12, c[UR6][RZ+0x4];[1:7:{2}:1:0]
    LDC R13, c[UR6][R5+0x8];[2:7:{}:1:0]
    LDCU UR10, c[UR6][UR8+0x4];[3:7:{}:1:0]
    UMOV UR11, UR10;[7:7:{3}:8:1]
    IADD3 R14, PT, PT, RZ, UR10, RZ;[7:7:{3}:8:1]
    LDC R15, c[UR12][R5+0xc];[5:7:{4}:1:0]
    STG.E.128 desc[{UR4,UR5}][{R8,R9}+0x0], {R12,R13,R14,R15};[7:7:{0,1,2,5}:1:0]
    EXIT;[7:7:{}:5:0]
}
"""


def descriptor(va, size):
    if va % 64 or not 0 < va < 1 << 57 or size % 16 or not 0 < size < 1 << 17:
        raise ValueError("invalid Hopper+ constant buffer address or size")
    return (va >> 6) | ((size >> 4) << 51)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emit", type=Path, help="write a cubin without launching")
    args = parser.parse_args()
    cubin = assemble(SOURCE, arch="sm120", strict_deps=True)
    if args.emit:
        args.emit.write_bytes(cubin)
        return
    mod = CudaModule(cubin)
    out = mod.devmem_alloc(32 * 16)
    inputs = [mod.devmem_alloc(256) for _ in range(2)]
    try:
        for i, ptr in enumerate(inputs):
            words = [0x12340000 + (i << 16) + j for j in range(64)]
            mod.device_write(ptr, struct.pack("<64I", *words))
        for i in (0, 1, 0):
            mod.device_write(out, bytes(32 * 16))
            mod.launch("read_cx", grid=(1,), block=(32,),
                       args=[out, descriptor(inputs[i], 256), descriptor(inputs[1-i], 256)])
            mod.synchronize()
            result = mod.device_read(out, 32 * 16)
            base = 0x12340000 + (i << 16)
            for lane, row in enumerate(struct.iter_unpack("<4I", result)):
                expected = (base + 1, base + lane + 2, base + 5, (base ^ 0x10000) + lane + 3)
                if row != expected:
                    raise AssertionError((i, lane, row, expected))
            print(f"buffers {i}/{1-i}: LDC immediate, LDC lane, LDCU uniform: 32/32 OK")
    finally:
        for ptr in [*inputs, out]:
            mod.devmem_free(ptr)


if __name__ == "__main__":
    main()
