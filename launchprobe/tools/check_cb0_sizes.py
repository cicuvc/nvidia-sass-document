#!/usr/bin/env python3
"""Offline size/aligned sweep check for ordinary sizecheck.cu launches.

Pass the cubin built from target/sizecheck.cu and one NVTRACE_DUMP_DIR per
process, in salt order.  The tool never opens a CUDA device and never follows
any address recorded in the trace.
"""
import argparse
import struct
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from cubin_reader import read_cubin

from parse_seg import parse


SIZES = [1, 4, 8, 12, 15, 16, 17, 20, 24, 31, 32, 33, 40, 48, 56, 63, 64]
CB0_PREFIX = 896
HIGH_MASK = (1 << 19) - 1


def align_up(value, alignment):
    return (value + alignment - 1) & ~(alignment - 1)


def expected_payload(size, token):
    out = bytearray(size)
    out[0] = size
    for i in range(1, size):
        out[i] = (size + i * 17 + token * 3) & 0xFF
    return bytes(out)


def check_cubin(path):
    kernels = read_cubin(str(path))
    if len(kernels) != len(SIZES):
        raise ValueError(
            f"{path}: expected {len(SIZES)} kernels, got {len(kernels)}")
    seen = {}
    for kernel in kernels.values():
        if not kernel.name.startswith("probe_"):
            raise ValueError(f"{path}: unexpected kernel {kernel.name}")
        size = int(kernel.name.split("_", 1)[1])
        if size not in SIZES:
            raise ValueError(f"{path}: unexpected kernel {kernel.name}")
        params = [(p.offset, p.size) for p in kernel.kparams]
        if params != [(0, size)]:
            raise ValueError(
                f"{path}: {kernel.name} KPARAM_INFO={params}")
        cb_size = int.from_bytes(kernel.attributes[0x19], "little")
        if cb_size != size:
            raise ValueError(
                f"{path}: {kernel.name} CBANK_PARAM_SIZE={cb_size}")
        cbank = struct.unpack("<II", kernel.attributes[0x0A])
        if (cbank[1] & 0xFFFF) != 0x380 or (cbank[1] >> 16) != size:
            raise ValueError(
                f"{path}: {kernel.name} PARAM_CBANK={cbank!r}")
        seen[size] = kernel.name
    if sorted(seen) != SIZES:
        raise ValueError(f"{path}: missing ABI sizes {set(SIZES) - set(seen)}")
    return seen


def launch_samples(directory):
    found = []
    for path in sorted(directory.glob("nvtrace-seg-*-????.bin")):
        records = parse(path.read_bytes(), {})
        for i, rec in enumerate(records):
            if rec["mthd"] != 0x1B4 or rec["cnt"] != 224 or i < 3:
                continue
            if i + 5 >= len(records):
                continue
            dma = records[i - 3:i + 8]
            seq = [(r["mthd"], r["cnt"]) for r in dma]
            if seq[:4] != [
                    (0x188, 2), (0x180, 2), (0x1B0, 1), (0x1B4, 224)]:
                continue
            if seq[4:8] != [
                    (0x188, 2), (0x180, 2), (0x1B0, 1),
                    (0x1B4, dma[7]["cnt"])]:
                continue
            if dma[1]["data"] != (CB0_PREFIX, 1):
                continue
            if len({r["subch"] for r in dma}) != 1:
                continue
            qmds = [
                r["data"][2:] for r in records[i + 5:]
                if r["subch"] == rec["subch"] and r["mthd"] == 0x318
                and r["cnt"] == 98 and len(r["data"]) == 98
            ]
            if len(qmds) != 1:
                raise ValueError(
                    f"{path}: expected one subsequent QMD, got {len(qmds)}")

            image = rec["data"]
            base = (dma[0]["data"][0] << 32) | dma[0]["data"][1]
            params = (dma[4]["data"][0] << 32) | dma[4]["data"][1]
            begin = image[0x348 // 4] | (image[0x34C // 4] << 32)
            end = image[0x350 // 4] | (image[0x354 // 4] << 32)
            logical = dma[5]["data"][0]
            payload = struct.pack(
                f"<{len(dma[7]['data'])}I", *dma[7]["data"])

            qmd = qmds[0]
            if (qmd[0x38 // 4] >> 16) & 0xFF != 0x50:
                raise ValueError(f"{path}: expected QMD 5.0")
            if not (qmd[0xE8 // 4] & 1):
                raise ValueError(f"{path}: CB0 valid bit is clear")
            lo, hi = qmd[0xA8 // 4:0xB0 // 4]
            decoded = ((hi & HIGH_MASK) << 38) | (lo << 6)
            desc_size = (hi >> 19) << 4

            found.append({
                "segment": path.name,
                "base": base,
                "params": params,
                "begin": begin,
                "end": end,
                "logical": logical,
                "payload": payload,
                "lo": lo,
                "hi": hi,
                "decoded": decoded,
                "desc_size": desc_size,
            })
            break
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cubin", type=Path, required=True)
    ap.add_argument("--samples", action="store_true",
                    help="print every launch instead of one row per size")
    ap.add_argument("dirs", nargs="+", type=Path)
    args = ap.parse_args()

    try:
        kernels = check_cubin(args.cubin)
    except (OSError, ValueError) as e:
        ap.error(str(e))
    print(f"cubin={args.cubin} kernels={len(kernels)} "
          f"kparam_sizes={','.join(map(str, SIZES))}")

    rows = []
    for salt, directory in enumerate(args.dirs):
        found = launch_samples(directory)
        if len(found) != len(SIZES):
            ap.error(
                f"{directory}: expected {len(SIZES)} launches, "
                f"got {len(found)}")
        for size, row in zip(SIZES, found):
            # The target submits kernels in SIZES order on one stream.
            marker = row["payload"][0] if row["payload"] else None
            if marker != size:
                ap.error(
                    f"{directory}: launch order mismatch: marker={marker}, "
                    f"expected size={size}")
            if row["logical"] != size:
                ap.error(
                    f"{directory}: ABI={size}, 0x180 logical={row['logical']}")
            if row["payload"][:size] != expected_payload(size, salt):
                ap.error(
                    f"{directory}: payload marker mismatch for size={size}")
            if len(row["payload"]) != align_up(size, 4):
                ap.error(
                    f"{directory}: size={size} transport="
                    f"{len(row['payload'])}, expected dword align")
            if row["params"] != row["begin"]:
                ap.error(
                    f"{directory}: size={size} param DMA target != bound")
            if row["begin"] != row["base"] + CB0_PREFIX:
                ap.error(
                    f"{directory}: size={size} bound != CB0+0x380")
            if row["end"] - row["begin"] != size:
                ap.error(
                    f"{directory}: size={size} bound length="
                    f"{row['end'] - row['begin']}")
            if row["desc_size"] != align_up(CB0_PREFIX + size, 16):
                ap.error(
                    f"{directory}: size={size} QMD size="
                    f"{row['desc_size']:#x}")
            if row["decoded"] != row["base"]:
                ap.error(
                    f"{directory}: size={size} CB0 address mismatch")
            row["abi"] = size
            row["salt"] = salt
            row["payload_bytes"] = len(row["payload"])
            rows.append(row)

    if args.samples:
        print("dir,segment,abi,logical,payload_bytes,param_bound,"
              "qmd_size,dma_base,token")
        for row in rows:
            print(
                f"{args.dirs[row['salt']].name},{row['segment']},"
                f"{row['abi']},{row['logical']},{row['payload_bytes']},"
                f"{row['end'] - row['begin']},{row['desc_size']:#x},"
                f"{row['base']:#x},{row['salt']}")
    else:
        counts = Counter(row["abi"] for row in rows)
        print("sample,abi,logical,payload_bytes,param_bound,qmd_size")
        seen = set()
        for row in rows:
            size = row["abi"]
            if size in seen:
                continue
            seen.add(size)
            print(
                f"{counts[size]},{size},{row['logical']},"
                f"{row['payload_bytes']},{row['end'] - row['begin']},"
                f"{row['desc_size']:#x}")

    high = {row["hi"] & HIGH_MASK for row in rows}
    address_matched = sum(row["decoded"] == row["base"] for row in rows)
    logical_exact = sum(row["logical"] == row["abi"] for row in rows)
    transport_aligned = sum(
        row["payload_bytes"] == align_up(row["abi"], 4) for row in rows)
    qmd_aligned = sum(
        row["desc_size"] == align_up(CB0_PREFIX + row["abi"], 16)
        for row in rows)
    print(
        f"n={len(rows)} qmd_addr_matched={address_matched} "
        f"logical_exact={logical_exact} "
        f"transport_dword_aligned={transport_aligned} "
        f"qmd_16b_aligned={qmd_aligned} "
        f"high={','.join(map(hex, sorted(high)))}")


if __name__ == "__main__":
    main()
