"""Compile PTX special-register reads offline and check their SASS behavior."""
import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semu.tools.triton_replay import Arena, Launch, execute  # noqa: E402


# H100 and GB202 probes each launched one thread with 777 dynamic bytes.
# SM100 uses the Blackwell constant0 layout and the H100 warp capacity.
DYNAMIC = 777
FIXED = ("gridid", "nwarpid", "warpid", "smid", "nsmid", "total_smem_size",
         "dynamic_smem_size", "reserved_smem_offset_begin", "reserved_smem_offset_end",
         "reserved_smem_offset_cap", "reserved_smem_offset_0")
TIMERS = {
    "clock64": ("CLOCKLO", 64),
    "clock": ("CLOCKLO", 32),
    "clock_hi": ("CLOCKHI", 32),
    "globaltimer": ("GLOBALTIMERLO", 64),
    "globaltimer_lo": ("GLOBALTIMERLO", 32),
    "globaltimer_hi": ("GLOBALTIMERHI", 32),
}
MONITORS = tuple(f"pm{i}{suffix}" for i in range(8) for suffix in ("", "_64"))
REGISTERS = FIXED + MONITORS + tuple(TIMERS)


def ptx(arch):
    code = [".version 8.8", f".target sm_{arch}", ".address_size 64",
            ".visible .entry read_regs(.param .u64 dst) {",
            ".reg .b64 %d, %q;", ".reg .b32 %r;", "ld.param.u64 %d, [dst];"]
    for index, name in enumerate(REGISTERS):
        wide = name in ("gridid", "globaltimer") or name.endswith("64")
        size, reg = (64, "%q") if wide else (32, "%r")
        code += [f"mov.b{size} {reg}, %{name};", f"st.global.u{size} [%d+{8*index}], {reg};"]
    return "\n".join([*code, "ret;", "}", ""])


def timer_pcs(cli, cubin):
    text = subprocess.check_output([cli, "disasm", cubin, "read_regs"], text=True)
    pattern = r"/\*([0-9a-f]+)\*/\s+CS2R\.(32|64)\s+.*?, SR_(CLOCKLO|CLOCKHI|GLOBALTIMERLO|GLOBALTIMERHI)"
    return {(name, int(width)): int(pc, 16) for pc, width, name in re.findall(pattern, text)}


def check(cli, cubin, arch, pcs, mode, khz=None):
    arena = Arena()
    offset = arena.buffer(bytes(8 * len(REGISTERS))).offset
    init = cubin.with_suffix(".bin")
    init.write_bytes(arena.before)
    launch = Launch(arch, "read_regs", (1, 1, 1), (1, 1, 1), (1, 1, 1),
                    1024 + DYNAMIC, struct.pack("<Q", offset).hex(), arena.segments, len(arena.before))
    extra = []
    if khz:
        # Drive both counters past 2^32 without issuing billions of NOPs.
        extra = ["--sm-count=7", "--hazards=trap", "--issue-trace",
                 "--icache-miss-cycles=2000000000", f"--clock-khz={khz}"]
    data, report = execute(cli, launch, cubin, init, mode, extra)
    end = offset + 8 * len(REGISTERS)
    if data[:offset] != arena.before[:offset] or data[end:] != arena.before[end:]:
        raise AssertionError("special register store crossed the output bounds")
    values = dict(zip(REGISTERS, struct.unpack_from(f"<{len(REGISTERS)}Q", data, offset), strict=True))
    expected = dict(zip(FIXED, (1, 48 if arch == 120 else 64, 0, 0, 7 if khz else 1,
                                896, DYNAMIC, 0, 288, 1024, 0 if arch == 90 else 64), strict=True))
    expected.update(dict.fromkeys(MONITORS, 0))
    if khz:
        cycles = {issue["pc"]: issue["cycle"] for issue in report["mechanism"]["issues"]}
        for name, key in TIMERS.items():
            value = cycles[pcs[key]]
            if name.startswith("globaltimer"):
                value = value * 1_000_000 // khz
            if name.endswith("_hi"):
                value >>= 32
            expected[name] = value & ((1 << key[1]) - 1)
    mismatches = {name: (values[name], want) for name, want in expected.items() if values[name] != want}
    if mismatches:
        raise AssertionError(f"sm{arch} {mode} {khz} kHz, observed vs expected {mismatches}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True)
    parser.add_argument("--ptxas", default="ptxas")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-sregs-") as tmp:
        for arch in (90, 100, 120):
            source = Path(tmp) / f"sm{arch}.ptx"
            cubin = source.with_suffix(".cubin")
            source.write_text(ptx(arch))
            subprocess.run([args.ptxas, f"-arch=sm_{arch}", source, "-o", cubin], check=True)
            pcs = timer_pcs(args.cli, cubin)
            for mode in ("precise", "fast"):
                check(args.cli, cubin, arch, pcs, mode)
            for khz in (1_500_000, 777_777):
                check(args.cli, cubin, arch, pcs, "mechanism", khz)
            print(f"sm{arch} special registers passed three modes and two clock rates")


if __name__ == "__main__":
    main()
