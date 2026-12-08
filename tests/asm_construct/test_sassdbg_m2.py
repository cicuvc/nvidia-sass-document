import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import assemble, assemble_flat, CudaModule
from sassdbg.lift import RawInst, _repair_lines, convert, lift, roundtrip, normalize_source
from sassdbg.instrument import instrument
from sassdbg.tracer import decode_thread

# ---------------------------------------------------------------------------
# sassdbg M2 — cubin round-trip + lift->instrument->run pipeline.
#
# tests/m2_smoke.cubin is an unmodified nvcc build of tests/m2_smoke.cu
# (float b[i] = 2*a[i]+1).  The test checks:
#   1. lift + re-encode is byte-exact vs the original cubin text section
#   2. the lifted kernel's #fn carries the real param signature (from the
#      .nv.info KPARAM records), incl. the 4-byte scalar between two pointers
#   3. instrument(lift(kernel)) assembles, launches and computes correctly
#   4. the trace records the FFMA result and the STG (with MEMOLD undo)
# ---------------------------------------------------------------------------

ok = True
def check(name, cond, extra=""):
    global ok
    if not cond:
        ok = False
    print(f"{'ok ' if cond else 'FAIL'} {name:<52} {extra}")

CUBIN = str(Path(__file__).resolve().parents[1] / "m2_smoke.cubin")

# --- 1. byte-exact round-trip ---------------------------------------------
check("cubin round-trip byte-exact", roundtrip(CUBIN))

fns = lift(CUBIN)
src = fns["k"]

# --- 2. param signature ----------------------------------------------------
check("param signature lifted", src.splitlines()[0] == "#fn k(p0<8>, p1<8>, p2<4>) {",
      src.splitlines()[0])

# cuobjdump prints QMMA's wide operands as scalar bases.  The lifter repairs
# every occurrence of the same form in one pass instead of restarting the
# whole function once per instruction.
qmma_lines = [
    "QMMA.16832.F32.E4M3.E4M3 R4, R68, R72, RZ;[7:7:{}:1:0]",
    "QMMA.16832.F32.E4M3.E4M3 R8, R76, R74, RZ;[7:7:{}:1:0]",
]
fixed = _repair_lines(qmma_lines)
check("bulk wide-register repair covers repeated QMMA",
      "{R4,R5,R6,R7}" in fixed[0] and "{R8,R9,R10,R11}" in fixed[1]
      and "{R72,R73}" in fixed[0] and "{R74,R75}" in fixed[1],
      str(fixed))

# causal-conv1d's division slow path spells a raw FP32 NaN through MUFU's
# immediate operand. The lifter must preserve the sign and quiet bit.
mufu_qnan = convert(RawInst(
    0x1c30, "MUFU.RSQ R8, -QNAN",
    0xffc0000000087908, 0x000fe20000001400))
check("MUFU -QNAN becomes exact raw immediate",
      mufu_qnan == "MUFU.RSQ R8, 0fffc00000;[7:7:{}:1:0]", mufu_qnan)
check("lifted MUFU QNAN re-encodes exactly",
      assemble_flat(mufu_qnan) ==
      [(0xffc0000000087908, 0x000fe20000001400)])

brxu = ("BRXU {UR4,UR5}, -0x11f0;[7:7:{1}:5:0]")
brxu_word = assemble_flat(brxu)[0]
brxu_lifted = convert(RawInst(0x11e0, "BRXU UR4 -0x11f0",
                             *brxu_word))
check("cuobjdump BRXU implicit UR pair", brxu_lifted == brxu,
      brxu_lifted)
check("lifted BRXU re-encodes exactly",
      assemble_flat(brxu_lifted) == [brxu_word])

warpsync_word = assemble_flat(
    "WARPSYNC.COLLECTIVE R15, 0x50;[7:7:{}:5:0]")[0]
warpsync_lifted = convert(RawInst(0xa630, "WARPSYNC.COLLECTIVE R15, 0xa680",
                                 *warpsync_word))
check("WARPSYNC.COLLECTIVE absolute target becomes a label",
      warpsync_lifted.startswith("WARPSYNC.COLLECTIVE R15, #label(L_a680);"),
      warpsync_lifted)

# --- 3. instrument + run ---------------------------------------------------
ik = instrument(normalize_source(src))
mod = CudaModule(assemble(ik.source, check_deps=False))
n = 8
a = mod.devmem_alloc(n * 4)
b = mod.devmem_alloc(n * 4)
trace = mod.devmem_alloc(n * ik.per_thread_bytes)
mod.device_write(a, struct.pack(f"<{n}f", *range(n)))
mod.launch(ik.kernel_name, grid=(1,), block=(n,), args=[a, b, n, trace])
mod.synchronize()
got = struct.unpack(f"<{n}f", mod.device_read(b, n * 4))
want = tuple(2.0 * i + 1.0 for i in range(n))
check("instrumented lifted kernel computes b=2a+1", got == want, str(got))

# --- 4. trace content (thread 3) -------------------------------------------
sidecar = json.loads(ik.sidecar())
raw = mod.device_read(trace + 3 * ik.per_thread_bytes, ik.per_thread_bytes)
steps = decode_thread(raw, sidecar)
texts = [s["text"] for s in steps]
ffma = next((s for s in steps if s["text"].startswith("FFMA")), None)
stg = next((s for s in steps if s["text"].startswith("STG")), None)
check("trace covers all executed steps (no early EXIT for tid 3)",
      any(t.startswith("STG") for t in texts) and
      not any(t.startswith("@P0 EXIT") and not s["changes"] == []  # noqa
              for t, s in zip(texts, steps)))
ffma_val = None
if ffma:
    for ch in ffma["changes"]:
        if ch[0] == "REG" and ch[1] == 7:
            ffma_val = struct.unpack("<f", struct.pack("<I", ch[2][0]))[0]
check("FFMA step records R7 = 2*3+1 = 7.0", ffma_val == 7.0, str(ffma_val))
mem = None
memold = None
if stg:
    for ch in stg["changes"]:
        if ch[0] == "MEM":
            mem = ch
        elif ch[0] == "MEMOLD":
            memold = ch
check("STG step records MEM write of 7.0",
      mem is not None and mem[2] == struct.unpack("<I", struct.pack("<f", 7.0))[0],
      str(mem))
check("STG step records MEMOLD undo (old value 0)",
      memold is not None and memold[2] == 0, str(memold))

print("\n=== sassdbg M2 pipeline:", "ALL PASS ===" if ok else "FAILURES ===")
sys.exit(0 if ok else 1)
