"""Exercise SRZ pair and single-word writes on nonzero registers on sm_120."""
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, MatchError, assemble_kernel, import_sass, schedule_sass


SOURCE = """#fn clear_pairs(out<8>) {
    LDC.64 {R20,R21}, #param(out);
    LDCU.64 {UR0,UR1}, #spec_const(SLOT_DEFAULT_CDESC);
    S2R R22, SR_TID.X;
    IMAD.WIDE.U32 {R20,R21}, R22, 0x30, {R20,R21};
    LOP3.LUT R23, R22, 0x1, RZ, 0xc0, !PT;
    ISETP.EQ.AND P0, PT, R23, 0x0, PT;
    MOV32I R0, 0xdeadbeef;
    MOV32I R4, 0x01234567;
    MOV32I R5, 0xfedcba98;
    MOV32I R6, 0xaaaaaaaa;
    MOV32I R7, 0x55555555;
    MOV32I R8, 0x11111111;
    MOV32I R9, 0x22222222;
    MOV32I R10, 0x33333333;
    MOV R11, R22;
    MOV32I R12, 0xabcdabcd;
    MOV32I R13, 0x12341234;
    MOV32I R14, 0x77777777;
    MOV32I R15, 0x88888888;
    CS2R {R4,R5}, SRZ;
    CS2R.32 R6, SRZ;
    @P0 CS2R {R8,R9}, SRZ;
    @!P0 CS2R.32 R10, SRZ;
    MOV.64 {R12,R13}, RZ;
    CS2R.64 {R14,R15}, SRZ;
    STG.E.128 desc[{UR0,UR1}][{R20,R21}], {R4,R5,R6,R7};
    STG.E.128 desc[{UR0,UR1}][{R20,R21}+0x10], {R8,R9,R10,R11};
    STG.E.128 desc[{UR0,UR1}][{R20,R21}+0x20], {R12,R13,R14,R15};
    EXIT;
}"""


def main():
    try:
        import_sass("CS2R {R3,R4}, SRZ;")
    except MatchError as exc:
        assert "MISALIGNED_REG_ERROR" in str(exc)
    else:
        raise AssertionError("odd pair accepted")
    sass = schedule_sass(SOURCE)
    machine = import_sass(sass)
    machine.verify_schedule()
    clears = [i for i in machine.instructions if i.mnemonic == "CS2R"]
    assert [set(i.writes) for i in clears] == [
        {("GPR", n) for n in group} for group in ((4, 5), (6,), (8, 9), (10,), (14, 15))]
    assert all(i.controls["wr_sb"] == 7 for i in clears)
    image = assemble_kernel(sass, arch="sm120", strict_deps=True)
    assert image.encoded == machine.encode()
    mod = CudaModule(image.code)
    size = 128 * 48
    ptr = mod.devmem_alloc(size)
    try:
        mod.device_write(ptr, b"\xab" * size)
        mod.launch("clear_pairs", grid=(1,), block=(128,), args=[ptr])
        mod.synchronize()
        data = mod.device_read(ptr, size)
    finally:
        mod.devmem_free(ptr)
    for tid, row in enumerate(struct.iter_unpack("<12I", data)):
        pred = (0x11111111, 0x22222222, 0) if tid & 1 else (0, 0, 0x33333333)
        assert row == (0, 0, 0, 0x55555555, *pred, tid, 0, 0, 0, 0), (tid, row)
    print("PASS sm_120 CS2R SRZ, scalar, pair, predicate and MOV.64 RZ control (128 threads)")


if __name__ == "__main__":
    main()
