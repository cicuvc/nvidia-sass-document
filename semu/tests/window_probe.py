#!/usr/bin/env python3
"""Check the QSPC predicate and GPR together. CPU by default, --gpu for GB202.

The reference values were recorded from two short SM120 launches. No test
dereferences the addresses under query. The low bits of Rd give membership,
bit 31 marks addresses outside the valid part of the selected windows.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["ASSEMBLER_ARCH"] = "sm120"
from assembler import assemble  # noqa: E402


# Address -> Rd, independent of which predicate we request.
CASES = {
    0: 1, 0x80: 1, 0x2001000: 1, 0x4000000: 1,
    0x3000000: 0x80000004, 0x3EFFFFF: 0x80000004,
    0x3FFF9BF: 0x80000004, 0x3FFF9C0: 4, 0x3FFFDC0: 4, 0x3FFFFFF: 4,
    0x100000000: 10, 0x1000003FF: 10, 0x100000400: 10, 0x100000BFF: 10,
    0x100000C00: 0x8000000A, 0x100FFFFFF: 0x8000000A,
    0x101000400: 0x80000008, 0x180000400: 0x80000008, 0x1FF000400: 0x80000008,
    0x200000400: 1, 0x123456789ABC: 1,
}
SELECTORS = {"G": 1, "L": 4, "S": 2, "D": 8}


def kernel() -> bytes:
    text = [
        "#fn space(out<8>) {", "#pragma MAXREG_COUNT(32)", "#pragma SHARED(2048)",
        "LDC.64 {R6,R7}, #param(out);[0:7:{}:4:1]",
        "LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[1:7:{}:4:1]",
    ]
    for i, address in enumerate(CASES):
        text += [
            f"MOV32I R2, 0x{address & 0xffffffff:x};[7:7:{{0,1,2}}:5:1]",
            f"MOV32I R3, 0x{address >> 32:x};[7:7:{{}}:5:1]",
        ]
        for j, space in enumerate(SELECTORS):
            text += [
                f"QSPC.E.{space} P0, R10, [{{R2,R3}}];[1:7:{{2}}:2:1]",
                "SEL R11, RZ, 0x1, !P0;[7:7:{1}:7:1]",
                f"STG.E.64 desc[{{UR4,UR5}}][{{R6,R7}}+0x{32 * i + 8 * j:x}], "
                "{R10,R11};[7:2:{}:5:1]",
            ]
    text += ["EXIT;[7:7:{2}:5:1]", "}"]
    return assemble("\n".join(text))


def on_gpu(blob: bytes, size: int) -> bytes:
    from assembler import CudaModule

    mod = CudaModule(blob)
    address = mod.devmem_alloc(size)
    try:
        mod.launch("space", grid=(1,), block=(1,), args=[address])
        mod.synchronize()
        return mod.device_read(address, size)
    finally:
        mod.devmem_free(address)


def check(label: str, data: bytes) -> None:
    for i, (address, flags) in enumerate(CASES.items()):
        for j, (name, selected) in enumerate(SELECTORS.items()):
            got = struct.unpack_from("<II", data, 32 * i + 8 * j)
            expected = (flags, int(bool(flags & selected)))
            if got != expected:
                raise AssertionError(f"{label} QSPC.{name} {address:#x} {got} != {expected}")
    print(f"{label} matched {len(CASES) * len(SELECTORS)} QSPC predicate/GPR pairs")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--gpu", action="store_true", help="also run one thread on a visible SM120")
    args = parser.parse_args()
    blob = kernel()
    size = 32 * len(CASES)
    if args.gpu:
        check("SM120", on_gpu(blob, size))
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        (path / "space.cubin").write_bytes(blob)
        (path / "input").write_bytes(bytes(size))
        for mode in ("precise", "fast", "mechanism"):
            subprocess.run([str(args.cli), "run", "--" + mode, "--summary", "--shared-size=3072",
                            "--param-hex=0000000000000000", f"--global-file={path / 'input'}",
                            f"--global-out={path / 'output'}", str(path / "space.cubin"),
                            "_Z5space", "1", "1"], check=True, stdout=subprocess.DEVNULL)
            check(mode, (path / "output").read_bytes())


if __name__ == "__main__":
    main()
