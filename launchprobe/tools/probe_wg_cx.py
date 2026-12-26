#!/usr/bin/env python3
"""sm_120: rebind two constant views per 128-thread group in a single CTA."""
import argparse
import struct
from pathlib import Path

from probe_ldc_cx import CudaModule, assemble, descriptor

# WG0 stays on the supervisor view. WG1/2 sometimes cooperate, sometimes
# switch independently. WG3 can reuse code constants with different params.
PLAN = (
    (0, 1, 1, 3),
    (0, 3, 2, 1),
    (0, 2, 3, 2),
    (0, 2, 2, 3),
) * 16
MODULE = (0, 1, 1, 2)
SENTINEL = 0x51A7C0DE
THREADS = 512

# The BAR is only a test rendezvous: all warps install their descriptors
# before reading them. R10 indexes records, R11 indexes output rows.
LDG_BIND = """
    IMAD.WIDE.U32 {R8,R9}, R10, 0x10, {R2,R3};[7:7:{}:8:1]
    LDG.E.128 {R12,R13,R14,R15}, desc[{UR4,UR5}][{R8,R9}];[0:7:{}:1:0]
    NOP;[7:7:{0}:8:1]
    R2UR UR6, R12;[7:7:{0}:8:1]
    R2UR UR7, R13;[7:7:{}:8:1]
    R2UR UR8, R14;[7:7:{}:8:1]
    R2UR UR9, R15;[7:7:{}:8:1]
    NOP;[7:7:{}:8:1]
    NOP;[7:7:{}:8:1]
    NOP;[7:7:{}:8:1]
"""

# Alternative for an immutable directory: root CX -> two child CX descriptors.
CX_BIND = """
    IMAD R8, R10, 0x10, RZ;[7:7:{}:8:1]
    R2UR UR12, R8;[7:7:{}:8:1]
    NOP;[7:7:{}:8:1]
    NOP;[7:7:{}:8:1]
    NOP;[7:7:{}:8:1]
    LDCU.128 {UR16,UR17,UR18,UR19}, c[UR10][UR12+0x0];[5:7:{}:1:0]
    UMOV UR20, UR16;[7:7:{5}:8:1]
    UMOV UR21, UR18;[7:7:{}:8:1]
    UMOV UR22, UR17;[7:7:{}:8:1]
    UMOV UR23, UR19;[7:7:{}:8:1]
"""

SOURCE = """
#fn wg_cx(table<8>, out<8>, sentinel<4>) {
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
    ROOT #param(table);[1:7:{}:1:0]
    LDC.64 {R6,R7}, #param(out);[2:7:{}:1:0]
    S2R R4, SR_TID.X;[3:7:{}:5:1]
    SHF.R.U32.HI R10, RZ, 0x7, R4;[7:7:{3}:6:1]
    LOP3.LUT R5, R4, 0x1f, RZ, 0xc0, !PT;[7:7:{}:6:1]
    MOV R11, R4;[7:7:{}:6:1]
    IMAD R5, R5, 0x4, RZ;[7:7:{}:6:1]
    NOP;[7:7:{0,1,2}:6:1]
#def_label(next)
BIND
    IMAD.WIDE.U32 {R16,R17}, R11, 0x10, {R6,R7};[7:7:{}:8:1]
RENDEZVOUS
    LDC R20, c[PARAMS][RZ+0x0];[0:7:{WAIT}:1:0]
    LDC R21, c[PARAMS][R5+0x4];[1:7:{}:1:0]
    LDC R22, c[CONSTS][R5+0x8];[2:7:{}:1:0]
    LDC R23, #param(sentinel);[3:7:{}:1:0]
    STG.E.128 desc[{UR4,UR5}][{R16,R17}], {R20,R21,R22,R23};[7:4:{0,1,2,3}:5:1]
    IADD3 R11, R11, 0x200, RZ;[7:7:{}:5:1]
    IADD3 R10, R10, 0x4, RZ;[7:7:{4}:5:1]
    ISETP.LT.U32.AND P0, PT, R10, RECORDS, PT;[7:7:{}:13:1]
    @P0 BRA #label(next);[7:7:{}:6:0]
    EXIT;[7:7:{}:5:0]
}
""".replace("RECORDS", str(4 * len(PLAN)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emit", type=Path, help="only write the cubin")
    parser.add_argument("--cx-table", action="store_true", help="fetch the descriptor pair by LDCU.128 CX")
    parser.add_argument("--sync", action="store_true", help="test all 16 warps after a CTA rendezvous")
    args = parser.parse_args()
    src = (SOURCE.replace("ROOT", "LDCU.64 {UR10,UR11}," if args.cx_table else "LDC.64 {R2,R3},")
           .replace("WAIT", "5" if args.cx_table else "0")
           .replace("BIND", CX_BIND if args.cx_table else LDG_BIND)
           .replace("PARAMS", "UR16" if args.cx_table else "UR6")
           .replace("CONSTS", "UR18" if args.cx_table else "UR8")
           .replace("RENDEZVOUS", "    BAR.SYNC 0x0;[7:7:{}:6:0]" if args.sync else ""))
    cubin = assemble(src, arch="sm120", strict_deps=True)
    if args.emit:
        args.emit.write_bytes(cubin)
        return
    mod = CudaModule(cubin)
    allocations = []

    def upload(data):
        ptr = mod.devmem_alloc(len(data))
        allocations.append(ptr)
        mod.device_write(ptr, data)
        return ptr

    def view(base):
        data = struct.pack("<64I", *(base + i for i in range(64)))
        return descriptor(upload(data), len(data))

    try:
        params = [view(0xA0000000 + (i << 16)) for i in range(4)]
        consts = [view(0xB0000000 + (i << 16)) for i in range(3)]
        table = upload(b"".join(struct.pack("<QQ", params[t], consts[MODULE[t]])
                                for tasks in PLAN for t in tasks))
        root = descriptor(table, 64 * len(PLAN)) if args.cx_table else table
        size = len(PLAN) * THREADS * 16
        out = upload(bytes(size))
        mod.launch("wg_cx", grid=(1,), block=(THREADS,), args=[root, out, SENTINEL])
        mod.synchronize()
        data = mod.device_read(out, size)
        for step, tasks in enumerate(PLAN):
            for tid in range(THREADS):
                t, lane = tasks[tid // 128], tid % 32
                a = 0xA0000000 + (t << 16)
                b = 0xB0000000 + (MODULE[t] << 16)
                expected = (a, a + 1 + lane, b + 2 + lane, SENTINEL)
                got = struct.unpack_from("<4I", data, 16 * (step * THREADS + tid))
                if got != expected:
                    raise AssertionError((step, tid, got, expected))
        print(f"PASS: {len(PLAN)} rounds x {THREADS} threads, 4 words each")
    finally:
        for ptr in reversed(allocations):
            mod.devmem_free(ptr)


if __name__ == "__main__":
    main()
