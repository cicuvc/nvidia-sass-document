#!/usr/bin/env python3
"""Half-accumulator MMA boundary cases. CPU-only unless --gpu is explicit.

One CTA of eight warps evaluates four instructions. Each thread operates
on 40 bytes per instruction. Only the two D words must change.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tests.tensor_sm120_probe import launch_gpu  # noqa: E402

TYPES = (("f16", 8), ("f16", 16), ("e4m3", 32), ("e5m2", 32))
FORMAT = {"f16": (10, 15, 16), "e4m3": (3, 7, 8), "e5m2": (2, 15, 8)}
BYTES_PER_LANE = 40
REFERENCE = ROOT / "semu/tests/data/gb202_matrix_half.bin"
INPUT_SHA256 = "66914ee4e1fc1b24e413e7585e0acb131f3b3ac2564d3ecd380dd029094a7b9d"


def operands(fmt, k, warp):
    """Return row-major matrices A, B-transpose, and C as raw elements."""
    m, bias, width = FORMAT[fmt]
    sign, one = 1 << (width - 1), bias << m
    biggest = sign - 2 if fmt == "e4m3" else sign - (1 << m) - 1

    def power(exponent):
        e = exponent + bias
        return e << m if e > 0 else 1 << (m + e - 1)

    a = [[0] * k for _ in range(16)]
    b = [[0] * k for _ in range(8)]
    c = [[0] * 8 for _ in range(16)]
    if warp == 0:
        # A half-ULP tie and small perturbations at the FDA guard positions.
        # Use C=128 for E4M3 so the smallest perturbation is representable.
        e = 7 if fmt == "e4m3" else 0
        for i in range(16):
            a[i][0] = one | (sign if i & 1 else 0)
            a[i][1] = power(-9 if e else -12) | (sign if i & 2 else 0)
            c[i][:] = [((15 + e) << 10) | ((i >> 2) & 1) | (i >> 3 << 15)] * 8
        for j in range(8):
            b[j][0] = power(e - 11)
            # In E4M3 the epsilon bytes are subnormals.
            b[j][1] = j if e else (0 if j == 0 else power(-13) + ((j - 1) << (m - 1)))
    elif warp == 1:
        for i in range(16):
            a[i][0] = (0, 1, 2, 3, 5, (1 << m) - 1, 1 << m, (1 << m) + 1)[i % 8]
            a[i][0] |= sign if i >= 8 else 0
            c[i][:] = [0, 0, 0, 0, 1, 0x8001, 0x3ff, 0x8400]
        for j in range(8):
            b[j][0] = power((-9 if fmt == "e5m2" else -1) + j % 4)
            if j == 2:
                b[j][0] |= 1 << (m - 1)
    elif warp == 2:
        for i in range(16):
            a[i][0] = (biggest - i % 8) | (sign if i >= 8 else 0)
            c[i][:] = [0, 0, 0x7bff, 0xfbff, 0x4800, 0x4c00, 0x5000, 0x5400]
        for j in range(8):
            b[j][0] = power((0, 1, 1, 1, 0, 0, 0, 0)[j])
    elif warp == 3:
        # Include signed zeros, NaN payloads and (where available) infinity.
        for i in range(16):
            a[i][0] = (0, sign, one, one | sign, biggest + 1, (biggest + 1) | sign,
                       sign - 1, sign * 2 - 1)[i % 8]
            if i >= 8:
                c[i][:] = [0x8000, 0, 0x7c00, 0xfc00, 0x7e01, 0xffff, 0, 0x8000]
        for j in range(8):
            b[j][0] = a[j][0]
    else:
        rng = random.Random(51017 + 31 * k + width + warp)

        def number():
            e = rng.randrange(max(1, bias - 6), bias + 5)
            return (rng.getrandbits(1) * sign) | (e << m) | rng.getrandbits(m)

        for matrix in (a, b):
            for row in matrix:
                row[:] = [number() for _ in row]
                if warp == 4:
                    for j in range(1, k, 2):
                        row[j] = row[j - 1] ^ (sign if matrix is a else 0)
        for i in range(16):
            c[i][:] = [rng.getrandbits(1) << 15 for _ in range(8)] if warp == 4 else [
                (rng.getrandbits(1) << 15) | (rng.randrange(7, 19) << 10) | rng.getrandbits(10)
                for _ in range(8)]
    return a, b, c


def data():
    buf = bytearray()
    for fmt, k in TYPES:
        width = FORMAT[fmt][2]
        step = 32 // width
        for warp in range(8):
            a, b, c = operands(fmt, k, warp)
            for lane in range(32):
                row, q = divmod(lane, 4)

                def word(matrix, group, band):
                    values = matrix[row + 8 * band]
                    start = (group * 4 + q) * step
                    return sum(x << (i * width) for i, x in enumerate(values[start:start + step]))

                ra = [word(a, g, i) for g in range(2) for i in range(2)]
                rb = [word(b, g, 0) for g in range(2)]
                rc = [c[r][2 * q] | c[r][2 * q + 1] << 16 for r in (row, row + 8)]
                buf.extend(struct.pack("<10I", *ra, *rb, *rc, 0xdeadbeef, 0xdeadbeef))
    return bytes(buf)


def source(arch=120):
    lines = [
        ".version 8.8", f".target sm_{arch}a", ".address_size 64",
        ".visible .entry probe(.param .u64 values) {", ".reg .u32 %t;",
        ".reg .b32 %v<10>;", ".reg .u64 %ptr;",
        "mov.u32 %t,%tid.x;", "ld.param.u64 %ptr,[values];",
        f"mad.wide.u32 %ptr,%t,{BYTES_PER_LANE},%ptr;",
    ]
    for i, (fmt, k) in enumerate(TYPES):
        offset = 256 * BYTES_PER_LANE * i
        for j in range(8):
            lines.append(f"ld.global.b32 %v{j},[%ptr+{offset+4*j}];")
        kind = ".kind::f8f6f4" if k == 32 and arch == 120 else ""
        a = "{%v0,%v1}" if k == 8 else "{%v0,%v1,%v2,%v3}"
        b = "{%v4}" if k == 8 else "{%v4,%v5}"
        lines.append(f"mma.sync.aligned.m16n8k{k}.row.col{kind}.f16.{fmt}.{fmt}.f16 "
                     "{%v8,%v9}, " + a + ", " + b + ", {%v6,%v7};")
        for j in (8, 9):
            lines.append(f"st.global.b32 [%ptr+{offset+4*j}],%v{j};")
    return "\n".join(lines + ["ret;", "}", ""])


def results(raw, initial):
    if len(raw) != len(initial):
        raise AssertionError("matrix image size changed")
    out = bytearray()
    for i in range(0, len(initial), BYTES_PER_LANE):
        if raw[i:i+32] != initial[i:i+32]:
            raise AssertionError("matrix input changed")
        out.extend(raw[i+32:i+40])
    return bytes(out)


def compare(name, output):
    expected = REFERENCE.read_bytes()
    if len(output) != 8192 or len(expected) != 8192:
        raise AssertionError("wrong number of FP16 outputs")
    pairs = zip(struct.iter_unpack("<H", output), struct.iter_unpack("<H", expected))
    for i, (a, b) in enumerate(pairs):
        if a == b:
            continue
        op, slot = divmod(i, 1024)
        warp, slot = divmod(slot, 128)
        lane, register = divmod(slot, 4)
        row, col = lane // 4 + 8 * (register // 2), 2 * (lane % 4) + register % 2
        fmt, k = TYPES[op]
        raise AssertionError(f"{name} {fmt} K={k} warp={warp} D[{row},{col}] "
                             f"got 0x{a[0]:04x}, expected 0x{b[0]:04x}")
    print(f"{name} 4096/4096 SM120 half outputs matched")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--ptxas", default="ptxas")
    parser.add_argument("--gpu", action="store_true", help="run a single CTA on SM120")
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-half-") as tmp:
        dest = args.keep or Path(tmp)
        dest.mkdir(parents=True, exist_ok=True)
        text = dest / "half.ptx"
        cubin = dest / "half.cubin"
        text.write_text(source())
        subprocess.run([args.ptxas, "-arch=sm_120a", str(text), "-o", str(cubin)], check=True)
        buf = data()
        if sha256(buf).hexdigest() != INPUT_SHA256:
            raise AssertionError("inputs differ from the archived SM120 measurement")
        path = dest / "initial.bin"
        path.write_bytes(buf)
        modes = ("gpu",) if args.gpu else ("precise", "mechanism", "fast")
        for mode in modes:
            if mode == "gpu":
                got = launch_gpu(cubin, buf)
            else:
                image = dest / "actual.bin"
                flags = ["--fast-fallback=exceptional"] if mode == "fast" else []
                subprocess.run([args.cli, "run", "--summary", "--" + mode, *flags,
                                f"--global-file={path}", f"--global-out={image}",
                                cubin, "probe", "1", "256"], check=True, stdout=subprocess.PIPE)
                got = image.read_bytes()
            output = results(got, buf)
            (dest / f"{mode}.bin").write_bytes(output)
            compare(mode, output)


if __name__ == "__main__":
    main()
