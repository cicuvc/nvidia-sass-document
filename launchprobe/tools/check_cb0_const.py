#!/usr/bin/env python3
"""Offline CB0/user-constant phase check for ordinary constprobe captures.

Pass a cubin built from target/constprobe_kernel.cu and one
NVTRACE_DUMP_DIR per constprobe process.  The tool never opens a CUDA device
and never dereferences an address found in the trace.
"""
import argparse
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from cubin_reader import ELFReader, read_cubin

from parse_seg import parse


INITIAL = (0x11111111, 0x22222222, 0x33333333, 0x44444444)
UPDATED = (0xDEADBEEF, 0xCAFEBABE, 0x13579BDF, 0x2468ACE0)
PARAM64 = (0xCBA0000000010000, 0xCBA0000000010001)
PARAM32 = (0xCB000001, 0xCB000002)
READBACK_MAGIC = 0x43423043
HIGH_MASK = (1 << 19) - 1
CB0_PREFIX = 896
PARAM_SIZE = 20


def align_up(value, alignment):
    return (value + alignment - 1) & ~(alignment - 1)


def section_names(el):
    data = el.data
    shstr_off, shstr_size = el._section_bounds(el.e_shstrndx)
    shstr = data[shstr_off:shstr_off + shstr_size]
    names = []
    for index in range(el.e_shnum):
        ent = el.e_shoff + index * el.e_shentsize
        name_off = struct.unpack_from("<I", data, ent)[0]
        end = shstr.index(b"\x00", name_off)
        names.append(shstr[name_off:end].decode(errors="replace"))
    return names


def symbol_map(el):
    _, sym_off, sym_size, _ = el.sections[".symtab"]
    _, str_off, str_size, _ = el.sections[".strtab"]
    strings = el.data[str_off:str_off + str_size]
    out = {}
    for index in range(sym_size // 24):
        ent = sym_off + index * 24
        name_off = struct.unpack_from("<I", el.data, ent)[0]
        shndx = struct.unpack_from("<H", el.data, ent + 6)[0]
        value = struct.unpack_from("<Q", el.data, ent + 8)[0]
        size = struct.unpack_from("<Q", el.data, ent + 16)[0]
        if name_off == 0:
            continue
        end = strings.index(b"\x00", name_off)
        name = strings[name_off:end].decode(errors="replace")
        out[name] = (value, size, shndx)
    return out


def check_cubin(path):
    el = ELFReader(path.read_bytes())
    names = section_names(el)
    symbols = symbol_map(el)
    if "user_const" not in symbols:
        raise ValueError(f"{path}: missing user_const symbol")
    value, size, shndx = symbols["user_const"]
    if value != 0 or size != 16 or names[shndx] != ".nv.constant3":
        raise ValueError(
            f"{path}: user_const is not a 16 B .nv.constant3 object")
    const3 = el.section(".nv.constant3")
    if const3 != struct.pack("<4I", *INITIAL):
        raise ValueError(f"{path}: unexpected .nv.constant3 bytes")

    kernels = list(read_cubin(str(path)).values())
    if len(kernels) != 1 or kernels[0].name != "const_probe":
        raise ValueError(f"{path}: expected exactly one const_probe kernel")
    kernel = kernels[0]
    params = [(p.offset, p.size) for p in kernel.kparams]
    if params != [(0, 8), (8, 8), (16, 4)]:
        raise ValueError(f"{path}: unexpected KPARAM_INFO {params}")
    cb_size = int.from_bytes(kernel.attributes[0x19], "little")
    if cb_size != PARAM_SIZE:
        raise ValueError(f"{path}: CBANK_PARAM_SIZE={cb_size}")
    cbank = struct.unpack("<II", kernel.attributes[0x0A])
    if (cbank[1] & 0xFFFF) != 0x380 or (cbank[1] >> 16) != PARAM_SIZE:
        raise ValueError(f"{path}: unexpected PARAM_CBANK {cbank!r}")
    const0_size = el.sections[".nv.constant0.const_probe"][2]
    if const0_size != 0x380 + PARAM_SIZE:
        raise ValueError(
            f"{path}: unexpected .nv.constant0 size {const0_size:#x}")

    sass = subprocess.check_output(
        ["/usr/local/cuda/bin/cuobjdump", "--dump-sass", str(path)],
        text=True)
    required_sass = [
        r"LDC\.64\s+\S+,\s*c\[0x0\]\[0x380\]",
        r"LDC\.64\s+\S+,\s*c\[0x0\]\[0x388\]",
        r"LDCU\s+\S+,\s*c\[0x0\]\[0x390\]",
        r"LDCU\.128\s+\S+,\s*c\[0x3\]\[URZ\]",
    ]
    for pattern in required_sass:
        if not re.search(pattern, sass):
            raise ValueError(f"{path}: missing SASS pattern {pattern}")
    return {
        "symbol": "user_const",
        "symbol_size": size,
        "kparams": params,
        "cbank_param_size": cb_size,
        "sass_loads": [
            "LDC.64 c[0x0][0x380]",
            "LDC.64 c[0x0][0x388]",
            "LDCU c[0x0][0x390]",
            "LDCU.128 c[0x3][URZ]",
        ],
    }


def read_readback(path):
    data = path.read_bytes()
    if len(data) != 16 + 16 + 2 * 64:
        raise ValueError(f"{path}: bad readback length {len(data)}")
    magic, version, launches, slots = struct.unpack_from("<4I", data)
    if (magic, version, launches, slots) != (READBACK_MAGIC, 1, 2, 6):
        raise ValueError(f"{path}: bad readback header")
    sym, sym_size, reserved = struct.unpack_from("<QII", data, 16)
    if sym_size != 16 or reserved != 0:
        raise ValueError(f"{path}: bad readback symbol header")
    out = []
    for phase in range(2):
        param64, param32, phase_reserved = struct.unpack_from(
            "<QII", data, 32 + phase * 64)
        got = list(struct.unpack_from("<6Q", data, 48 + phase * 64))
        if phase_reserved != 0:
            raise ValueError(f"{path}: bad phase reserved word")
        out.append({
            "param64": param64,
            "param32": param32,
            "got": got,
        })
    return sym, out


def descriptor(qmd, index):
    lo = qmd[0xA8 // 4 + 2 * index]
    hi = qmd[0xAC // 4 + 2 * index]
    return {
        "lo": lo,
        "hi": hi,
        "va": ((hi & HIGH_MASK) << 38) | (lo << 6),
        "size": (hi >> 19) << 4,
        "valid": (qmd[0xE8 // 4] >> (4 * index)) & 1,
    }


def segment_seq(path):
    match = re.search(r"-(\d{4})\.bin$", path.name)
    if not match:
        raise ValueError(f"{path}: cannot parse sequence")
    return int(match.group(1))


def phase_sequences(log_path):
    stage_for_mark = {
        "constprobe module load begin": "module",
        "constprobe module load end": None,
        "constprobe launch initial": "initial",
        "constprobe update begin": "update",
        "constprobe update end": None,
        "constprobe launch updated": "updated",
        "constprobe done": None,
    }
    seen_marks = []
    stages = {}
    stage = None
    for line in log_path.read_text(errors="replace").splitlines():
        if '"ev":"mark"' not in line:
            continue
        if '"ev":"gpfifo"' in line:
            raise ValueError(f"{log_path}: malformed event line")
        msg_match = re.search(r'"msg":"([^"]+)"', line)
        if msg_match and msg_match.group(1) in stage_for_mark:
            msg = msg_match.group(1)
            seen_marks.append(msg)
            stage = stage_for_mark[msg]
            continue
        continue

    # Re-scan because marks and gpfifo lines are interleaved.
    stage = None
    for line in log_path.read_text(errors="replace").splitlines():
        if '"ev":"mark"' in line:
            match = re.search(r'"msg":"([^"]+)"', line)
            if match and match.group(1) in stage_for_mark:
                stage = stage_for_mark[match.group(1)]
        elif '"ev":"gpfifo"' in line and stage is not None:
            match = re.search(r'"seq":(\d+)', line)
            if match:
                stages[int(match.group(1))] = stage
    return seen_marks, stages


def launch_from_segment(path, records, sym):
    for i, rec in enumerate(records):
        if rec["mthd"] != 0x1B4 or rec["cnt"] != 224 or i < 3:
            continue
        if i + 5 > len(records):
            continue
        dma = records[i - 3:i + 5]
        seq = [(r["mthd"], r["cnt"]) for r in dma]
        expected = [
            (0x188, 2), (0x180, 2), (0x1B0, 1), (0x1B4, 224),
            (0x188, 2), (0x180, 2), (0x1B0, 1),
            (0x1B4, PARAM_SIZE // 4),
        ]
        if seq != expected or len({r["subch"] for r in dma}) != 1:
            continue
        if dma[1]["data"] != (CB0_PREFIX, 1):
            continue
        if dma[5]["data"] != (PARAM_SIZE, 1):
            continue

        image = rec["data"]
        base = (dma[0]["data"][0] << 32) | dma[0]["data"][1]
        params_va = (dma[4]["data"][0] << 32) | dma[4]["data"][1]
        begin = image[0x348 // 4] | (image[0x34C // 4] << 32)
        end = image[0x350 // 4] | (image[0x354 // 4] << 32)
        payload = struct.pack(
            f"<{len(dma[7]['data'])}I", *dma[7]["data"])
        if (params_va, begin, end) != (
                base + 0x380, base + 0x380, base + 0x380 + PARAM_SIZE):
            raise ValueError(f"{path}: inconsistent CB0 parameter bounds")
        param64, param32 = struct.unpack_from("<QI", payload, 8)
        phase = None
        if (param64, param32) == (PARAM64[0], PARAM32[0]):
            phase = 0
        elif (param64, param32) == (PARAM64[1], PARAM32[1]):
            phase = 1
        else:
            raise ValueError(
                f"{path}: unexpected launch markers {param64:#x}/{param32:#x}")

        matches = []
        for qmd_rec in records:
            if not (qmd_rec["mthd"] == 0x318 and qmd_rec["cnt"] == 98
                    and len(qmd_rec["data"]) == 98):
                continue
            qmd = qmd_rec["data"][2:]
            if (qmd[0x38 // 4] >> 16) & 0xFF != 0x50:
                continue
            cb0 = descriptor(qmd, 0)
            cb3 = descriptor(qmd, 3)
            if cb0["va"] == base and cb3["va"] == sym:
                matches.append((qmd, cb0, cb3))
        if len(matches) != 1:
            raise ValueError(
                f"{path}: expected one QMD matching CB0/CB3, got {len(matches)}")
        qmd, cb0, cb3 = matches[0]
        if cb0["valid"] != 1 or cb3["valid"] != 1:
            raise ValueError(f"{path}: CB0/CB3 valid bits are not set")
        if cb0["size"] != align_up(CB0_PREFIX + PARAM_SIZE, 16):
            raise ValueError(f"{path}: unexpected CB0 descriptor size")
        if cb3["size"] != 16:
            raise ValueError(f"{path}: unexpected CB3 descriptor size")
        return {
            "segment": path.name,
            "seq": segment_seq(path),
            "phase": phase,
            "base": base,
            "cb0": cb0,
            "cb3": cb3,
        }
    return None


def scan_trace(directory):
    sym, readback = read_readback(directory / "constprobe-readback.bin")
    if [r["param64"] for r in readback] != list(PARAM64) or [
            r["param32"] for r in readback] != list(PARAM32):
        raise ValueError(f"{directory}: readback parameter markers mismatch")
    expects = [
        [PARAM32[0], PARAM64[0], *INITIAL],
        [PARAM32[1], PARAM64[1], *UPDATED],
    ]
    for phase in range(2):
        if readback[phase]["got"] != expects[phase]:
            raise ValueError(
                f"{directory}: GPU readback mismatch phase={phase}")

    writes = {}
    launches = {}
    for path in sorted(directory.glob("nvtrace-seg-*-????.bin")):
        records = parse(path.read_bytes(), {})
        seq = [(r["mthd"], r["cnt"]) for r in records[:4]]
        if seq == [
                (0x188, 2), (0x180, 2), (0x1B0, 1), (0x1B4, 4)]:
            dest = (records[0]["data"][0] << 32) | records[0]["data"][1]
            size_words = records[1]["data"]
            payload = tuple(records[3]["data"])
            if dest == sym and size_words == (16, 1):
                if payload == INITIAL:
                    if "initial" in writes:
                        raise ValueError(f"{directory}: duplicate initial write")
                    writes["initial"] = segment_seq(path)
                elif payload == UPDATED:
                    if "updated" in writes:
                        raise ValueError(f"{directory}: duplicate updated write")
                    writes["updated"] = segment_seq(path)

        launch = launch_from_segment(path, records, sym)
        if launch is not None:
            key = "initial" if launch["phase"] == 0 else "updated"
            if key in launches:
                raise ValueError(f"{directory}: duplicate {key} launch")
            launches[key] = launch

    if set(writes) != {"initial", "updated"}:
        raise ValueError(f"{directory}: did not find both symbol writes")
    if set(launches) != {"initial", "updated"}:
        raise ValueError(f"{directory}: did not find both launches")
    if writes["initial"] >= launches["initial"]["seq"]:
        raise ValueError(f"{directory}: initial write is after launch")
    if launches["initial"]["seq"] >= writes["updated"]:
        raise ValueError(f"{directory}: update is before initial launch")
    if writes["updated"] >= launches["updated"]["seq"]:
        raise ValueError(f"{directory}: updated launch is before update")

    marks, stages = phase_sequences(directory / "log")
    required_marks = [
        "constprobe module load begin",
        "constprobe module load end",
        "constprobe launch initial",
        "constprobe update begin",
        "constprobe update end",
        "constprobe launch updated",
        "constprobe done",
    ]
    if marks != required_marks:
        raise ValueError(f"{directory}: unexpected phase mark order {marks}")
    expected_stages = [
        (writes["initial"], "module"),
        (launches["initial"]["seq"], "initial"),
        (writes["updated"], "update"),
        (launches["updated"]["seq"], "updated"),
    ]
    for seq, expected in expected_stages:
        if stages.get(seq) != expected:
            raise ValueError(
                f"{directory}: seq {seq} stage={stages.get(seq)!r}, "
                f"expected {expected!r}")

    cb3_initial = launches["initial"]["cb3"]
    cb3_updated = launches["updated"]["cb3"]
    if cb3_initial != cb3_updated:
        raise ValueError(
            f"{directory}: CB3 descriptor changed across update")
    return {
        "sym": sym,
        "writes": writes,
        "launches": launches,
        "cb3": cb3_initial,
        "readback": readback,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cubin", type=Path, required=True)
    ap.add_argument("dirs", nargs="+", type=Path)
    args = ap.parse_args()

    try:
        cubin = check_cubin(args.cubin)
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        ap.error(str(e))
    print(f"cubin={args.cubin} symbol=.nv.constant3/user_const "
          f"size={cubin['symbol_size']} kparams={cubin['kparams']} "
          f"cbank_param_size={cubin['cbank_param_size']:#x} "
          f"param_base=0x380")
    print("sass_loads=" + ", ".join(cubin["sass_loads"]))

    rows = []
    for directory in args.dirs:
        try:
            rows.append((directory, scan_trace(directory)))
        except (OSError, ValueError) as e:
            ap.error(str(e))

    print("dir,symbol_va,initial_write,initial_launch,update,updated_launch,"
          "cb3_lo,cb3_hi,cb3_valid,cb0_initial,cb0_updated,cb3_same,readback")
    for directory, row in rows:
        cb3 = row["cb3"]
        print(
            f"{directory.name},{row['sym']:#x},"
            f"{row['writes']['initial']},{row['launches']['initial']['seq']},"
            f"{row['writes']['updated']},{row['launches']['updated']['seq']},"
            f"{cb3['lo']:#010x},{cb3['hi']:#010x},{cb3['valid']},"
            f"{row['launches']['initial']['base']:#x},"
            f"{row['launches']['updated']['base']:#x},1,1")
    print(
        f"n={len(rows)} direct_phase_order={len(rows)} "
        f"symbol_write_target_matched={len(rows)} "
        f"cb3_qmd_matched={len(rows)} qmd_cb3_unchanged={len(rows)} "
        f"readback_matched={len(rows)}")


if __name__ == "__main__":
    main()
