"""Measure whether a predicated EXIT observes PHASECHK's predicate on sm120."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble


def source(expected, stall, req, intervening=False):
    # The initial predicate is the opposite of the result. On a fresh count-1
    # barrier the parity-0 test is false and the parity-1 test is true.
    comparison = "NE" if expected else "EQ"
    parity = 0x80000000 if expected else 0
    filler = "MOV R6, 2;[7:7:{}:1:0]" if intervening else ""
    return f"""
    #fn probe(out<8>) {{
    #pragma SHARED(0x408)
    UMOV UR6, 0x400;[7:7:{{}}:5:1]
    #!mbarrier_init(UR6, 1)
    LDC.64 {{R2,R3}}, #param(out);[4:7:{{}}:2:0]
    MOV R4, 1;[7:7:{{4}}:6:1]
    MOV R5, {parity:#x};[7:7:{{}}:6:1]
    ISETP.{comparison}.AND P0, PT, RZ, RZ, PT;[7:7:{{}}:13:1]
    SYNCS.PHASECHK.TRANS64 P0, [RZ+UR6], R5;[1:7:{{}}:{stall}:0]
    {filler}
    @P0 EXIT;[7:7:{{{req}}}:5:0]
    STG.E [{{R2,R3}}], R4;[7:7:{{}}:5:0]
    EXIT;[7:7:{{}}:5:0]
    }}
    """


def measure(expected, stall, req, repeats=32, *, intervening=False):
    mod = CudaModule(assemble(source(expected, stall, req, intervening), arch="sm120", check_deps=False))
    out = mod.devmem_alloc(4)
    correct = 0
    try:
        for _ in range(repeats):
            mod.device_write(out, bytes(4))
            mod.launch("probe", grid=(1,), block=(1,), args=[out], shared_mem=0x408)
            mod.synchronize()
            actual = int.from_bytes(mod.device_read(out, 4), "little")
            correct += actual == int(not expected)
    finally:
        mod.devmem_free(out)
    return correct


if __name__ == "__main__":
    for expected in (False, True):
        for stall, req in ((2, ""), (2, "0"), (1, "1"), (2, "1"), (5, "1")):
            print(f"P0={int(expected)} W{stall} req={{{req}}}: "
                  f"{measure(expected, stall, req)}/32 correct", flush=True)
        for req in ("", "0", "1"):
            correct = measure(expected, 2, req, intervening=True)
            print(f"P0={int(expected)} W2 MOV req={{{req}}}: {correct}/32 correct", flush=True)
