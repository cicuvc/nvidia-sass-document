#!/usr/bin/env python3
"""Verify KPARAM, CB0 DMA bytes and GPU read-back for paramcheck captures.

Pass the cubin built from target/paramcheck.cu and one NVTRACE_DUMP_DIR per
process.  The tool is offline: it never opens a CUDA device and never follows
the VAs found in QMDs or DMA descriptors.
"""
import argparse
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from cubin_reader import read_cubin

from parse_seg import parse


PARAM_SIZE = 56
STRUCT_SIZE = 48
CB0_PREFIX = 896
HIGH_MASK = (1 << 19) - 1
READBACK_MAGIC = 0x43423050
FIELD_COUNT = 13

SEMANTIC_FIELDS = [
    (0x00, 1),
    (0x02, 2),
    (0x04, 4),
    (0x08, 8),
    (0x10, 2),
    (0x12, 1),
    (0x14, 4),
    (0x18, 4),
    (0x1c, 1),
    (0x1e, 2),
    (0x20, 4),
    (0x24, 4),
    (0x28, 8),
]
WIRE_FIELDS = [(0x01, 1), (0x13, 1), (0x1d, 1)]


def mark32(offset, token):
    return 0xCBA00000 | ((offset & 0xFF) << 8) | (token & 0xF)


def mark16(offset, token):
    return 0x9000 | ((token & 0xF) << 6) | (offset & 0x3F)


def mark8(field_id, token):
    return ((token & 0xF) << 4) | (field_id & 0xF)


def mark64(offset, token):
    return (mark32(offset + 4, token) << 32) | mark32(offset, token)


def expected_struct_bytes(token):
    out = bytearray(STRUCT_SIZE)
    struct.pack_into("<B", out, 0x00, mark8(1, token))
    struct.pack_into("<B", out, 0x01, mark8(2, token))
    struct.pack_into("<H", out, 0x02, mark16(0x02, token))
    struct.pack_into("<I", out, 0x04, mark32(0x04, token))
    struct.pack_into("<Q", out, 0x08, mark64(0x08, token))
    struct.pack_into("<H", out, 0x10, mark16(0x10, token))
    struct.pack_into("<B", out, 0x12, mark8(6, token))
    struct.pack_into("<B", out, 0x13, mark8(7, token))
    struct.pack_into("<I", out, 0x14, mark32(0x14, token))
    struct.pack_into("<I", out, 0x18, mark32(0x18, token))
    struct.pack_into("<B", out, 0x1C, mark8(9, token))
    struct.pack_into("<B", out, 0x1D, mark8(10, token))
    struct.pack_into("<H", out, 0x1E, mark16(0x1E, token))
    struct.pack_into("<I", out, 0x20, mark32(0x20, token))
    struct.pack_into("<I", out, 0x24, mark32(0x24, token))
    struct.pack_into("<Q", out, 0x28, mark64(0x28, token))
    return bytes(out)


def expected_outputs(token):
    return [
        mark8(1, token),
        mark16(0x02, token),
        mark32(0x04, token),
        mark64(0x08, token),
        mark16(0x10, token),
        mark8(6, token),
        mark32(0x14, token),
        mark32(0x18, token),
        mark8(9, token),
        mark16(0x1E, token),
        mark32(0x20, token),
        mark32(0x24, token),
        mark64(0x28, token),
    ]


def read_readback(path):
    data = path.read_bytes()
    if len(data) != 16 + 2 * (4 + FIELD_COUNT * 8):
        raise ValueError(f"{path}: bad readback length {len(data)}")
    magic, version, launches, fields = struct.unpack_from("<4I", data)
    if (magic, version, launches, fields) != (
            READBACK_MAGIC, 1, 2, FIELD_COUNT):
        raise ValueError(f"{path}: bad readback header")
    out = {}
    off = 16
    for _ in range(launches):
        token, = struct.unpack_from("<I", data, off)
        values = struct.unpack_from(
            f"<{FIELD_COUNT}Q", data, off + 4)
        if token in out:
            raise ValueError(f"{path}: duplicate token {token}")
        out[token] = list(values)
        off += 4 + FIELD_COUNT * 8
    return out


def sample_segments(directory):
    for path in sorted(directory.glob("nvtrace-seg-*-????.bin")):
        records = parse(path.read_bytes(), {})
        for i, rec in enumerate(records):
            if rec["mthd"] != 0x1B4 or rec["cnt"] != 224 or i < 3:
                continue
            if i + 5 >= len(records):
                continue
            dma = records[i - 3:i + 5]
            seq = [(r["mthd"], r["cnt"]) for r in dma]
            want = [
                (0x188, 2), (0x180, 2), (0x1B0, 1), (0x1B4, 224),
                (0x188, 2), (0x180, 2), (0x1B0, 1),
                (0x1B4, PARAM_SIZE // 4),
            ]
            if seq != want or len({r["subch"] for r in dma}) != 1:
                continue
            if dma[1]["data"] != (CB0_PREFIX, 1):
                continue
            if dma[5]["data"] != (PARAM_SIZE, 1):
                continue

            qmds = [
                r["data"][2:] for r in records[i + 5:]
                if r["subch"] == rec["subch"] and r["mthd"] == 0x318
                and r["cnt"] == 98 and len(r["data"]) == 98
            ]
            if len(qmds) != 1:
                raise ValueError(
                    f"{path}: expected one subsequent QMD, got {len(qmds)}")

            base = (dma[0]["data"][0] << 32) | dma[0]["data"][1]
            params = (dma[4]["data"][0] << 32) | dma[4]["data"][1]
            image = rec["data"]
            begin = image[0x348 // 4] | (image[0x34C // 4] << 32)
            end = image[0x350 // 4] | (image[0x354 // 4] << 32)
            if (params, begin, end) != (
                    base + CB0_PREFIX, base + CB0_PREFIX,
                    base + CB0_PREFIX + PARAM_SIZE):
                raise ValueError(f"{path}: inconsistent DMA bounds")

            payload = struct.pack(f"<{len(dma[7]['data'])}I",
                                  *dma[7]["data"])
            token = payload[4]
            if payload[:STRUCT_SIZE] != expected_struct_bytes(token):
                raise ValueError(
                    f"{path}: parameter bytes do not match token {token}")

            qmd = qmds[0]
            if (qmd[0x38 // 4] >> 16) & 0xFF != 0x50:
                raise ValueError(f"{path}: expected QMD 5.0")
            if not (qmd[0xE8 // 4] & 1):
                raise ValueError(f"{path}: CB0 valid bit is clear")
            lo, hi = qmd[0xA8 // 4:0xB0 // 4]
            aligned = (end - base + 15) & ~15
            if ((hi >> 19) << 4) != aligned:
                raise ValueError(f"{path}: QMD CB0 size disagrees")
            decoded = ((hi & HIGH_MASK) << 38) | (lo << 6)
            if decoded != base:
                raise ValueError(
                    f"{path}: CB0 address mismatch "
                    f"decoded={decoded:#x} dma={base:#x}")

            yield {
                "segment": path.name,
                "base": base,
                "params": params,
                "lo": lo,
                "hi": hi,
                "size": aligned,
                "token": token,
                "fields_ok": True,
            }
            break


def check_cubin(path):
    kernels = list(read_cubin(str(path)).values())
    if len(kernels) != 1 or kernels[0].name != "check_params":
        raise ValueError(f"{path}: expected exactly one check_params kernel")
    k = kernels[0]
    params = [(p.offset, p.size) for p in k.kparams]
    if params != [(0, STRUCT_SIZE), (STRUCT_SIZE, 8)]:
        raise ValueError(f"{path}: unexpected KPARAM_INFO {params}")

    cb_size = int.from_bytes(k.attributes[0x19], "little")
    if cb_size != PARAM_SIZE:
        raise ValueError(
            f"{path}: CBANK_PARAM_SIZE={cb_size}, expected {PARAM_SIZE}")
    cbank = struct.unpack("<II", k.attributes[0x0A])
    param_base = cbank[1] & 0xFFFF
    if param_base != 0x380 or cb_size != cbank[1] >> 16:
        raise ValueError(f"{path}: unexpected PARAM_CBANK {cbank!r}")

    cuobjdump = "/usr/local/cuda/bin/cuobjdump"
    text = subprocess.check_output(
        [cuobjdump, "--dump-sass", str(path)], text=True)
    load_re = re.compile(
        r"\b(LDCU?)((?:\.[A-Z0-9]+)*)\s+.*?"
        r"\bc\[0x0\]\[(0x[0-9a-fA-F]+)\]")
    loads = []
    spans = []
    for opcode, suffix, off_s in load_re.findall(text):
        off = int(off_s, 16)
        if not (param_base <= off < param_base + PARAM_SIZE):
            continue
        if ".128" in suffix:
            width = 16
        elif ".64" in suffix:
            width = 8
        elif ".U8" in suffix:
            width = 1
        elif ".U16" in suffix:
            width = 2
        else:
            width = 4
        loads.append(f"{opcode}{suffix} c[0x0][{off:#x}]")
        spans.append((off - param_base, off - param_base + width))

    for off, width in SEMANTIC_FIELDS + [(STRUCT_SIZE, 8)]:
        if not all(
                any(start <= pos < end for start, end in spans)
                for pos in range(off, off + width)):
            raise ValueError(
                f"{path}: no SASS load covers parameter bytes "
                f"[{off:#x},{off + width:#x})")
    return params, cb_size, loads


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cubin", type=Path, required=True)
    ap.add_argument("dirs", nargs="+", type=Path)
    args = ap.parse_args()

    try:
        kparams, cb_size, sass_loads = check_cubin(args.cubin)
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        ap.error(str(e))

    print(f"kparams={kparams} cbank_param_size={cb_size:#x} "
          f"param_base=0x380")
    print("sass_loads=" + ", ".join(sass_loads))

    rows = []
    all_tokens = []
    print("segment,dma_base,params_va,qmd_a8,qmd_ac,decoded,size,token")
    for index, directory in enumerate(args.dirs):
        pair = list(sample_segments(directory))
        if len(pair) != 2:
            ap.error(f"{directory}: expected two launches, got {len(pair)}")
        tokens = [row["token"] for row in pair]
        if tokens != [2 * index, 2 * index + 1]:
            ap.error(
                f"{directory}: tokens {tokens}, expected "
                f"{[2 * index, 2 * index + 1]}")
        all_tokens.extend(tokens)

        readback_path = directory / "paramcheck-readback.bin"
        if not readback_path.is_file():
            ap.error(f"{directory}: missing {readback_path.name}")
        try:
            readback = read_readback(readback_path)
        except ValueError as e:
            ap.error(str(e))
        if sorted(readback) != tokens:
            ap.error(f"{directory}: readback tokens {sorted(readback)}, "
                     f"captured tokens {tokens}")

        for row in pair:
            if readback[row["token"]] != expected_outputs(row["token"]):
                ap.error(
                    f"{directory}: readback mismatch token={row['token']}")
            print(
                f"{row['segment']},{row['base']:#x},{row['params']:#x},"
                f"{row['lo']:#010x},{row['hi']:#010x},"
                f"{((row['hi'] & HIGH_MASK) << 38) | (row['lo'] << 6):#x},"
                f"{row['size']:#x},{row['token']}")
            rows.append(row)

    if len(set(all_tokens)) != len(all_tokens):
        raise SystemExit("duplicate launch token across processes")
    high = {row["hi"] & HIGH_MASK for row in rows}
    print(f"n={len(rows)} kparam_matched={len(rows)} "
          f"dma_matched={len(rows)} readback_matched={len(rows)} "
          f"high={','.join(map(hex, sorted(high)))}")
    if len(high) == 1:
        raise SystemExit("Inconclusive: high field did not vary across processes")


if __name__ == "__main__":
    main()
