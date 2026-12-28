"""Single-warp CS2R-bracketed clearing spans with the tuned sm_120 controls."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import struct

from assembler import CudaModule
from .bf16_ldsm import schedule


OPS = {"cs2r": ("CS2R", "SRZ", 2), "cs2r32": ("CS2R.32", "SRZ", 1),
       "mov64": ("MOV.64", "RZ", 2), "mov": ("MOV", "RZ", 1)}
STRIDE = 1024


def build(kind, words):
    op, zero, width = OPS[kind]
    if not 0 <= words <= 192 or words % 4:
        raise ValueError("expected 0..192 words in groups of four")
    regs = range(16, 16 + words)
    lines = ["#fn measure(out<8>) {", "    #pragma MAXREG_COUNT(224)",
             "    LDC.64 {R0,R1}, #param(out);",
             "    LDCU.64 {UR0,UR1}, #spec_const(SLOT_DEFAULT_CDESC);",
             "    S2R R2, SR_TID.X;",
             f"    IMAD.WIDE.U32 {{R0,R1}}, R2, {STRIDE:#x}, {{R0,R1}};"]
    lines.extend(f"    MOV32I R{r}, 0xdeadbeef;" for r in regs)
    lines.extend(["    NOP;"] * 16)
    lines.append("    CS2R {R4,R5}, SR_CLOCKLO;")
    for r in regs[::width]:
        dest = f"R{r}" if width == 1 else f"{{R{r},R{r+1}}}"
        lines.append(f"    {op} {dest}, {zero};")
    lines.append("    CS2R {R6,R7}, SR_CLOCKLO;")
    for r in [4, *regs[::4]]:
        offset = 0 if r == 4 else 16 + (r - 16) * 4
        src = ",".join(f"R{r+i}" for i in range(4))
        lines.append(f"    STG.E.128 desc[{{UR0,UR1}}][{{R0,R1}}+{offset:#x}], {{{src}}};")
    sass, code = schedule("\n".join([*lines, "    EXIT;", "}", ""]))
    stalls = [int(n) for n in re.findall(r", (?:SRZ|RZ);\[\d:\d:\{[^}]*\}:(\d+):", sass)]
    if len(stalls) != words // width:
        raise ValueError("unexpected number of timed clears")
    return code, dict(sass=sass, cubin_sha256=sha256(code).hexdigest(),
                      words=words, instructions=len(stalls), stalls=sum(stalls))


def probe(kind, words, samples):
    cubin, row = build(kind, words)
    mod = CudaModule(cubin)
    ptr = mod.devmem_alloc(32 * STRIDE)
    spans = []
    try:
        for _ in range(samples + 4):
            mod.device_write(ptr, b"\xcd" * (32 * STRIDE))
            mod.launch("measure", grid=(1,), block=(32,), args=[ptr])
            mod.synchronize()
            data = mod.device_read(ptr, 32 * STRIDE)
            clocks = set()
            for lane in range(32):
                pos = lane * STRIDE
                start, end = struct.unpack_from("<QQ", data, pos)
                clocks.add(end - start)
                if any(data[pos+16:pos+16+4*words]):
                    raise ValueError(f"{kind} {words} failed to clear lane {lane}")
            if len(clocks) != 1 or min(clocks) <= 0:
                raise ValueError(f"inconsistent warp timestamps {clocks}")
            spans.append(clocks.pop())
    finally:
        mod.devmem_free(ptr)
    row["clocks"] = spans[4:]
    return row


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("-o", type=Path, default=Path("build/bf16-zero-pairs/clocks.json.gz"))
    parser.add_argument("--samples", type=int, default=51)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    rows = {}
    for kind in OPS:
        for n in (0, 64, 128, 192):
            row = rows[f"{kind}.{n}"] = probe(kind, n, args.samples)
            print(f"{kind:8} {n:3} words   {row['stalls']:3} stall sum   "
                  f"{median(row['clocks']):5} median clocks")
    args.o.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(args.o, "wt") as f:
        json.dump(rows, f, separators=(",", ":"))


if __name__ == "__main__":
    main()
