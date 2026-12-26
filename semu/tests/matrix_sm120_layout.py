#!/usr/bin/env python3
"""Check SM120 MOVM / LDSM against a 32-thread GB202 measurement.

The normal path assembles a cubin and runs it on the CPU. Explicit --gpu
runs one CTA instead. The input and output occupy 7936 bytes in total.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
GB202_DIGEST = "d22680012b84aa889d9dc3e4275ebca42e5f147ec8eadd508ad666d06021a374"


def data():
    # Place a distinct 10-bit ID in five corresponding two-bit slices.
    def digit(i, part):
        code = (201 * i + 2 * i * i + 87) & 1023
        return (code >> (2 * part)) & 3
    return [sum(digit(t * 16 + j, part) << (2 * j) for j in range(16))
            for part in range(5) for t in range(32)]


def variants():
    for bits, mov, ld in ((2, "M864", "M832"), (4, "M832", "M816")):
        for part in range(6):
            fmt = ("U" if part < 5 else "S") + f"{bits}TO{bits * 2}"
            idx = part % 5
            yield f"MOVM.{fmt}.{mov}", f"R{10 + idx}", 2
            yield f"LDSM.{fmt}.{ld}.2", f"[R2+{idx * 128}]", 2
    yield "MOVM.16.MT88", "R10", 1
    for fmt in ("U4x16P64TO8", "U6x16P32TO8"):
        yield f"LDSM.{fmt}.M816.1", "[R3]", 1
        yield f"LDSM.{fmt}.MT1616.1", "[R3]", 2
    yield "LDSM.8.MT1616.1", "[R3]", 2


def kernel():
    source = [
        "#fn k(buffer<8>) {", "    #pragma SHARED(0x400)",
        "    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:2:0]",
        "    LDC.64 {R6,R7}, #param(buffer);[0:7:{}:2:0]",
        "    S2R R0, SR_TID.X;[0:7:{}:5:1]",
        "    SHF.L.U32 R1, R0, 2, RZ;[7:7:{0}:5:1]",
        "    IADD3 R8, R6, R1, RZ;[7:7:{}:5:1]",
        "    IADD3 R9, R7, RZ, RZ;[7:7:{}:5:1]",
        "    IADD3 R4, R1, 0x400, RZ;[7:7:{}:5:1]",
        "    SHF.L.U32 R2, R1, 1, RZ;[7:7:{}:5:1]",
        "    SHF.L.U32 R3, R1, 2, RZ;[7:7:{}:5:1]",
        "    IADD3 R2, R2, 0x400, RZ;[7:7:{}:5:1]",
        "    IADD3 R3, R3, 0x400, RZ;[7:7:{}:5:1]",
    ]
    base = "desc[{UR4,UR5}][{R8,R9}"
    for j in range(5):
        source.append(f"    LDG.E R{10+j}, {base}+{128*j}];[1:7:{{}}:8:1]")
        source.append(f"    STS [R4+{128*j}], R{10+j};[2:7:{{1}}:8:1]")
    source.append("    BAR.SYNC 0;[0:7:{2}:8:1]")
    outputs = []
    for op, src, count in variants():
        dest = "R16" if count == 1 else "{R16,R17}"
        source.append(f"    {op} {dest}, {src};[1:7:{{0}}:8:1]")
        for i in range(count):
            off = 128 * (5 + len(outputs))
            source.append(f"    STG.E {base}+{off}], R{16+i};[7:0:{{{1-i}}}:8:1]")
            outputs.append((op, src, i))
    source.extend(["    EXIT;[7:7:{0}:5:1]", "}"])
    return "\n".join(source), outputs


def expected(words, op, src, reg, lane):
    kind = op.split(".")[1]
    if kind in ("U2TO4", "U4TO8", "S2TO4", "S4TO8"):
        # Each output word expands a halfword. For a fixed group of
        # four lanes, MOVM uses four adjacent RF words. LDSM instead
        # selects halfwords in two consecutive 8-row matrices.
        if op.startswith("MOVM"):
            base = (int(src[1:]) - 10) * 32
            half = 8 * (lane // 4) + 4 * reg + lane % 4
        else:
            base = int(src[4:-1]) // 4
            half = lane + 32 * reg
        chunk = words[base + half // 2] >> (16 * (half % 2))
        width = int(kind[1])
        result = 0
        for j in range(16 // width):
            value = (chunk >> (width * j)) & ((1 << width) - 1)
            if kind[0] == "S" and value >= 1 << (width - 1):
                value -= 1 << width
            result |= (value & ((1 << (2 * width)) - 1)) << (2 * width * j)
        return result

    # Control vectors for the halfword transpose and padded byte forms.
    rows = [sum(words[4 * r + j] << (32 * j) for j in range(4)) for r in range(16)]
    width = {"16": 16, "8": 8, "U4x16P64TO8": 4, "U6x16P32TO8": 6}[kind]
    count = 2 if width == 16 else 4
    result = 0
    for j in range(count):
        row, col = divmod(count * lane + j, count * 4)
        if ".MT" in op:
            row, col = col, row + 8 * reg
        value = (rows[row] >> (width * col)) & ((1 << width) - 1)
        result |= value << (32 // count * j)
    return result


def run(args, folder):
    sys.path.insert(0, str(ROOT))
    from assembler import assemble

    src, outputs = kernel()
    words = data()
    inputs = struct.pack(f"<{len(words)}I", *words)
    buf = inputs + struct.pack("<I", 0xdeadbeef) * (len(outputs) * 32)
    gold = inputs + b"".join(struct.pack("<I", expected(words, *op, lane))
                             for op in outputs for lane in range(32))
    if hashlib.sha256(gold).hexdigest() != GB202_DIGEST:
        raise RuntimeError("reference drift from the recorded GB202 output")
    blob = assemble(src)
    folder.mkdir(exist_ok=True, parents=True)
    cubin = folder / "layout.cubin"
    cubin.write_bytes(blob)
    (folder / "layout.sass").write_text(src)
    (folder / "initial.bin").write_bytes(buf)
    if args.gpu:
        from assembler import CudaModule
        module = CudaModule(blob)
        address = module.devmem_alloc(len(buf))
        try:
            module.device_write(address, buf)
            module.launch("k", grid=(1,), block=(32,), args=[address])
            module.synchronize()
            result = module.device_read(address, len(buf))
        finally:
            module.devmem_free(address)
        (folder / "gpu.bin").write_bytes(result)
    else:
        cmd = [str(args.cli), "run", "--" + args.mode, "--global=" + buf.hex(),
               str(cubin), "_Z1k", "1", "32"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode:
            raise RuntimeError(proc.stderr + proc.stdout[:500])
        result = bytes.fromhex(json.loads(proc.stdout)["global"])
        (folder / "cpu.bin").write_bytes(result)

    if len(result) != len(gold) or result[:len(inputs)] != inputs:
        raise RuntimeError("global buffer size or input changed")
    if result != gold:
        i = next(i for i, (x, y) in enumerate(zip(gold, result)) if x != y) // 4
        idx, lane = divmod(i - len(words), 32)
        raise RuntimeError(f"{outputs[idx]} lane {lane} expected "
                           f"{gold[4*i:4*i+4].hex()}, got {result[4*i:4*i+4].hex()}")
    print(f"{len(outputs) * 32} SM120 matrix layout words matched GB202")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--mode", choices=["precise", "fast", "mechanism"], default="precise")
    parser.add_argument("--keep", type=Path)
    parser.add_argument("--gpu", action="store_true", help="run once on a visible SM120 GPU")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        run(args, args.keep or Path(temporary))
