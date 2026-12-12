"""Measure source-slot and even/odd reuse across a waited LDS on RTX 5090.

Reduced from Triton FP64 dot i613..617. Each thread stores the last
consumer's result and, independently, the LDS result through the LSU.
"""
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble


THREADS = 128
OLD = (0x11, 0x12)
NEW = (0x21, 0x22)
PAIR = "MOV.64 {R36,R37}, {R18,R19}"
PRODUCER = "MOV.64 {R12,R13}, {R18,R19}"
EARLY = "STG.E.64 desc[{UR4,UR5}][{R24,R25}+0x8], {R18,R19};[7:0:{4}:2:0]"
STORE = "STL.64 [RZ+0xfffa10], {R16,R17};[7:0:{4}:2:0]"


def source(reuse, middle, consumer, producer=PRODUCER, before_store=""):
    # EARLY samples R18:R19 on the LSU before the fixed consumer issues.
    readback = "" if middle == EARLY else (
        "STG.E.64 desc[{UR4,UR5}][{R24,R25}+0x8], {R18,R19};[7:2:{}:8:1]")
    # One private 16-byte shared row and one 16-byte output per thread.
    return f"""#fn reuse_probe(out<8>) {{
    #pragma SHARED(3072)
    LDCU.64 {{UR4,UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:0]
    LDC.64 {{R6,R7}}, #param(out);[1:7:{{}}:2:0]
    S2R R2, SR_TID.X;[2:7:{{}}:2:0]
    IMAD.WIDE.U32 {{R24,R25}}, R2, 0x10, {{R6,R7}};[7:7:{{0,1,2}}:8:1]
    IMAD R3, R2, 0x10, RZ;[7:7:{{}}:8:1]
    MOV32I R4, 0x3f800000;[7:7:{{}}:5:1]
    MOV32I R5, 0x40000000;[7:7:{{}}:5:1]
    MOV32I R8, 0;[7:7:{{}}:5:1]
    MOV32I R9, 0;[7:7:{{}}:5:1]
    MOV32I R10, 0x21;[7:7:{{}}:5:1]
    MOV32I R11, 0x22;[7:7:{{}}:5:1]
    MOV32I R18, 0x11;[7:7:{{}}:5:1]
    MOV32I R19, 0x12;[7:7:{{}}:5:1]
    MOV32I R37, 0;[7:7:{{}}:5:1]
    STS.128 [R3+0x400], {{R8,R9,R10,R11}};[7:1:{{}}:5:1]
    BAR.SYNC 0;[7:7:{{1}}:6:1]
    {producer};[7:7:{{}}:1:0:{reuse}]
    {before_store}
    STL.64 [RZ+0xfffa00], {{R18,R19}};[7:4:{{}}:2:0]
    LDS.128 {{R16,R17,R18,R19}}, [R3+0x400];[4:3:{{4}}:2:0]
    {middle}
    {consumer}
    NOP;[7:7:{{}}:8:1]
    STG.E.64 desc[{{UR4,UR5}}][{{R24,R25}}], {{R36,R37}};[7:1:{{0,3}}:8:1]
    {readback}
    EXIT;[7:7:{{1,2}}:5:0]
}}"""


def cases():
    for stall in (1, 2, 3, 5, 8, 11):
        for end_group in (0, 1):
            consumer = PAIR + f";[7:7:{{}}:{stall}:{end_group}]"
            yield STORE, consumer, NEW, (OLD[0], NEW[1]) if end_group else OLD
    pair = PAIR + ";[7:7:{}:1:0]"
    # Wait for the store to release its inputs before sampling the same pair.
    yield EARLY, PAIR + ";[7:7:{0}:1:0]", NEW, OLD
    other = (0x3f800000, 0x40000000)
    yield STORE, "MOV.64 {R36,R37}, {R4,R5};[7:7:{}:1:0]", other, other
    for op, expected in [
        ("NOP", OLD),
        ("MOV R22, RZ", OLD),
        ("IADD3 R22, R4, RZ, RZ", OLD),
        ("IADD3 R22, RZ, RZ, R4", OLD),
        ("IADD3 R22, RZ, R4, RZ", (NEW[0], OLD[1])),
        ("IADD3 R22, RZ, R5, RZ", (OLD[0], NEW[1])),
        ("FFMA R22, R4, R4, R4", (NEW[0], OLD[1])),
        ("FFMA R22, R4, R5, R4", (OLD[0], NEW[1])),
        ("MOV.64 {R22,R23}, {R4,R5}", NEW),
    ]:
        yield op + ";[7:7:{4}:2:0]", pair, NEW, expected
    for op in ("MUFU.RCP R22, R4", "S2R R22, SR_TID.X",
               "DFMA {R22,R23}, {R4,R5}, {R18,R19}, RZ"):
        yield op + ";[0:7:{4}:2:0]", pair, NEW, OLD
    for word in (0, 1):
        for slot in range(3):
            op = _copy(36, slot, 18 + word)
            expected = OLD if slot == 1 else NEW
            yield STORE, op + ";[7:7:{}:1:0]", (NEW[word], 0), (expected[word], 0)


def _copy(dst, slot, reg):
    registers = ["RZ"] * 3
    registers[slot] = f"R{reg}"
    return f"IADD3 R{dst}, " + ", ".join(registers)


def samples():
    for middle, consumer, plain, reused in cases():
        for mask, expected in [(0, plain), (2, reused)]:
            yield source(mask, middle, consumer), expected

    # Isolate which scalar reads can replace a retained word. An unrelated
    # slot or the other bank leaves it stale, even after the LDS write.
    for slot in range(3):
        for word in (0, 1):
            producer = _copy(12, slot, 18 + word)
            consumer = _copy(36, slot, 18 + word) + ";[7:7:{}:1:0]"
            for other in range(3):
                for bank in (0, 1):
                    middle = _copy(28, other, 4 + bank) + ";[7:7:{4}:2:0]"
                    for mask in (0, 1 << slot):
                        hit = mask and (slot, word) != (other, bank)
                        expected = (OLD if hit else NEW)[word]
                        yield source(mask, middle, consumer, producer), (expected, 0)

    # A plain consumer can terminate a chain. Marking it for reuse can
    # leave the pair live across the following overwrite.
    consumer = PAIR + ";[7:7:{}:1:0]"
    for mask in (0, 2):
        for again in (0, 2):
            read = f"MOV.64 {{R28,R29}}, {{R18,R19}};[7:7:{{}}:2:0:{again}]"
            yield source(mask, STORE, consumer, before_store=read), OLD if again else NEW
        for end in (0, 1):
            middle = f"NOP;[7:7:{{4}}:2:{end}]"
            yield source(mask, middle, consumer), OLD if mask and not end else NEW


def run():
    for index, (code, expected) in enumerate(samples(), 1):
        mod = CudaModule(assemble(code))
        size = 16 * THREADS
        ptr = mod.devmem_alloc(size)
        try:
            mod.device_write(ptr, bytes(size))
            mod.launch("reuse_probe", block=(THREADS,), args=[ptr])
            rows = set(struct.iter_unpack("<4I", mod.device_read(ptr, size)))
            assert rows == {expected + NEW}, (index, code, rows, expected)
        finally:
            mod.devmem_free(ptr)
    print(f"{index} reuse configurations passed on {THREADS} threads each")


if __name__ == "__main__":
    run()
