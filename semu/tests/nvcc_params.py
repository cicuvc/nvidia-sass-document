#!/usr/bin/env python3
"""Exercise local, weak and large CUDA entry parameters entirely on the CPU."""

import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from semu.tools.audit_abi import inventory  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402

ONE = (1, 1, 1)
# Bytes in the by-value object. A pointer precedes it and a u32 follows.
# Probe both sides of the ptxas change at 4352 total parameter bytes,
# a PyTorch multi_tensor_apply size and the PTX 8.1+ 32764-byte limit.
CASES = {4340: ".visible", 4344: ".weak", 16384: ".visible", 25768: "", 32752: ""}
TAG = 0x97531bdf
TABLE = [i * i + 19 * i + 123 for i in range(32)]


def source(cuda):
    lines = [] if cuda else [".version 8.8", ".target sm_90", ".address_size 64"]
    for size, visibility in CASES.items():
        if cuda:
            lines.append(f"""
struct Payload{size} {{ unsigned data[{size // 4}]; }};
extern "C" __global__ void varied_{size}(unsigned *out, __grid_constant__ const Payload{size} input,
                                        unsigned tag) {{
    unsigned i = threadIdx.x;
    out[i] = input.data[i] ^ input.data[{size // 4 - 1} - i] ^ tag;
}}""")
        else:
            lines.append(f"""
{visibility} .entry fixed_{size}(.param .u64 .ptr.global.align 16 dst,
                                 .param .align 4 .b8 data[{size}], .param .u32 tag) {{
    .reg .u64 p;
    .reg .u32 r<4>;
    ld.param.u64 p, [dst];
    ld.param.u32 r0, [data];
    ld.param.u32 r1, [data+{size - 4}];
    ld.param.u32 r2, [tag];
    st.global.u32 [p], r0;
    st.global.u32 [p+4], r1;
    st.global.u32 [p+8], r2;
    ret;
}}""")
    if cuda:
        # For c[3] at 0xfff8 ptxas emits a direct LDC.64 with immediate -8.
        # The indexed load instead uses 0x10000 + 4 * tid and a signed -128.
        init = "0," * (16384 - len(TABLE)) + ",".join(map(str, TABLE))
        lines.append(f"""
__constant__ unsigned table[16384] = {{{init}}};
extern "C" __global__ void c3_tail(unsigned *out) {{
    const auto i = threadIdx.x;
    out[i] = i * table[16383] + table[16382] + table[16352 + i];
}}
""")
    return "\n".join(lines) + "\n"


def check_metadata(cli, cubin, cuda):
    # Verify both encodings were actually emitted. This uses the static
    # inventory, independent of semu's inspection and execution paths.
    report, = inventory([cubin], "cuobjdump", 1)
    counts = {(row["category"], row["key"]): row["count"] for row in report["rows"]}
    if not cuda:
        for binding, count in (("LOCAL", 2), ("WEAK", 1), ("GLOBAL", 2)):
            if counts.get(("entry", binding)) != count:
                raise AssertionError(f"expected {count} {binding} entries")
    for label in ("0x17 SVAL", "0x45 SVAL"):
        if not counts.get(("function_attr", label)):
            raise AssertionError(f"missing KPARAM record {label}")
    info = subprocess.run([cli, "inspect", cubin], capture_output=True, text=True, check=True)
    entries = {}
    name = None
    for line in info.stdout.splitlines():
        if match := re.match(r"  (\w+): text_sec=", line):
            name = match[1]
            entries[name] = []
        elif match := re.match(r"    param\[(\d+)\] off=(0x[0-9a-f]+) size=(\d+)", line):
            entries[name].append(tuple(int(value, 0) for value in match.groups()))
    for size in CASES:
        name = f"{'varied' if cuda else 'fixed'}_{size}"
        expected = [(0, 0, 8), (1, 8, size), (2, size + 8, 4)]
        if entries.get(name) != expected:
            raise AssertionError(f"{name} expected {expected}, found {entries.get(name)}")


def fixture(arch, size, cuda, cubin, path):
    arena = Arena()
    if size == 0:
        expected = [i * TABLE[-1] + TABLE[-2] + value for i, value in enumerate(TABLE)]
        dest = arena.buffer(b"\x95" * 128, struct.pack("<32I", *expected))
        desc = Launch(arch, "c3_tail", ONE, (32, 1, 1), ONE, 0, struct.pack("<Q", dest.offset).hex(),
                      arena.segments, len(arena.before))
        desc.save(path, cubin.read_bytes(), arena)
        return
    count = size // 4
    words = [(91 * i * i - 311 * i + 0x61234567) & 0xffffffff for i in range(count)]
    if cuda:
        expected = [words[i] ^ words[-1 - i] ^ TAG for i in range(32)]
    else:
        expected = [words[0], words[-1], TAG]
    dest = arena.buffer(b"\x95" * (4 * len(expected)), struct.pack(f"<{len(expected)}I", *expected))
    params = struct.pack(f"<Q{count}II", dest.offset, *words, TAG)
    kernel = f"{'varied' if cuda else 'fixed'}_{size}"
    block = (32, 1, 1) if cuda else ONE
    desc = Launch(arch, kernel, ONE, block, ONE, 0, params.hex(), arena.segments, len(arena.before))
    desc.save(path, cubin.read_bytes(), arena)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--nvcc", default="nvcc")
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    failed = []
    total = 0
    with tempfile.TemporaryDirectory(prefix="semu-params-") as tmp:
        tmp = Path(tmp)
        for cuda in (False, True):
            src = tmp / ("params.cu" if cuda else "params.ptx")
            src.write_text(source(cuda))
            for arch in (90, 100, 120):
                cubin = tmp / "params.cubin"
                subprocess.run([args.nvcc, "-cubin", f"-arch=sm_{arch}", src, "-o", cubin],
                               check=True, timeout=90)
                check_metadata(args.cli, cubin, cuda)
                for size in ([*CASES, 0] if cuda else CASES):
                    name = f"{src.suffix[1:]}_{size}" if size else "c3_tail"
                    case = (args.keep or tmp) / f"sm{arch}_{name}"
                    fixture(arch, size, cuda, cubin, case)
                    for mode in ("precise", "fast", "mechanism"):
                        total += 1
                        try:
                            extra = ["--hazards=trap"] if mode == "mechanism" else []
                            replay(args.cli, case, mode, extra, timeout=10)
                        except (AssertionError, RuntimeError, subprocess.TimeoutExpired) as error:
                            failed.append(f"{case.name} {mode} {error}")
    print(f"Entry parameter replays passed {total - len(failed)}/{total}")
    if failed:
        raise SystemExit("\n".join(failed))


if __name__ == "__main__":
    main()
