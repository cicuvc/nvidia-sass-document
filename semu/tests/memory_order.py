#!/usr/bin/env python3
"""Assemble PTX flag exchanges offline and verify SASS ordering on the CPU."""
import argparse
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


# CTA 1 publishes and CTA 0 polls. Sorting the events by CTA would invert
# communication. The CTA-scope variant uses two warps of one block instead.
CASES = {
    "device": ("gpu", "release", "acquire"),
    "system": ("sys", "release", "acquire"),
    "block": ("cta", "release", "acquire"),
    "fences": ("gpu", "fence", "fence"),
    "atomic": ("gpu", "atom_release", "atom_acquire"),
    "missing_release": ("gpu", "relaxed", "acquire"),
    "missing_acquire": ("gpu", "release", "relaxed"),
    "relaxed_rmw": ("gpu", "atom_relaxed", "atom_relaxed"),
}


def exchange(name, scope, producer, consumer):
    actor = "shr.u32 id, tid, 5;" if scope == "cta" else "mov.u32 id, %ctaid.x;"
    fence = f"fence.acq_rel.{scope};"
    if producer.startswith("atom_"):
        store = f"atom.{producer[5:]}.{scope}.global.exch.b32 old, [p+4], one;"
    elif producer == "fence":
        store = f"{fence} st.relaxed.{scope}.global.u32 [p+4], one;"
    else:
        store = f"st.{producer}.{scope}.global.u32 [p+4], one;"
    if consumer.startswith("atom_"):
        load = f"atom.{consumer[5:]}.{scope}.global.add.u32 flag, [p+4], 0;"
    else:
        order = "relaxed" if consumer == "fence" else consumer
        load = f"ld.{order}.{scope}.global.u32 flag, [p+4];"
    return f"""
.visible .entry {name}(.param .u64 buffer) {{
    .reg .u32 tid, lane, id, value, one, old, flag;
    .reg .u64 p, payload;
    .reg .pred pred;
    ld.param.u64 p, [buffer];
    mov.u32 tid, %tid.x;
    and.b32 lane, tid, 31;
    setp.ne.u32 pred, lane, 0;
    @pred ret;
    {actor}
    setp.eq.u32 pred, id, 0;
    @pred bra poll;
    mov.u32 value, 42;
    mov.u32 one, 1;
    st.global.u32 [p], value;
    {store}
    ret;
poll:
    {load}
    setp.eq.u32 pred, flag, 0;
    @pred bra poll;
    {fence if consumer == "fence" else ""}
    // Keep the payload load after the poll even in the relaxed controls.
    sub.u32 flag, flag, 1;
    mul.wide.u32 payload, flag, 4;
    add.u64 payload, p, payload;
    ld.global.u32 value, [payload];
    st.global.u32 [p+8], value;
    ret;
}}
"""


def check(cli, root, blob, arch, name, case):
    scope, producer, consumer = case
    racy = producer.endswith("relaxed") or consumer.endswith("relaxed")
    arena = Arena()
    # A same-value write gives a deterministic CPU reference for both
    # schedules of each intentionally unordered pair.
    initial = struct.pack("<III", 42 if racy else 0, 0, 0)
    ptr = arena.buffer(initial, struct.pack("<III", 42, 1, 42)).offset
    grid, block = (1, 64) if scope == "cta" else (2, 1)
    launch = Launch(arch, name, (grid, 1, 1), (block, 1, 1), (1, 1, 1), 0,
                    struct.pack("<Q", ptr).hex(), arena.segments, len(arena.before))
    launch.save(root, blob, arena)
    for mode in ("precise", "fast", "mechanism"):
        workers = 1 if name == "relaxed_rmw" else 2
        extra = [f"--workers={workers}", "--race", "--instruction-limit=25000"]
        if mode == "mechanism":
            extra.append("--hazards=trap")
        report = replay(cli, root, mode, extra)
        overlaps = [r["overlap"] for r in report["races"]]
        expected = [[ptr, ptr + 4]] if racy else []
        if overlaps != expected:
            raise AssertionError(f"sm{arch} {name} {mode} expected {expected}, got {overlaps}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--ptxas", default="ptxas")
    args = parser.parse_args()
    body = "".join(exchange(name, *case) for name, case in CASES.items())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "order.ptx"
        binary = root / "order.cubin"
        for arch in (90, 100, 120):
            header = f".version 8.8\n.target sm_{arch}\n.address_size 64\n"
            source.write_text(header + body)
            subprocess.run([args.ptxas, f"-arch=sm_{arch}", str(source), "-o", str(binary)],
                           check=True)
            blob = binary.read_bytes()
            for name, case in CASES.items():
                check(args.cli, root, blob, arch, name, case)
            print(f"sm{arch} passed {len(CASES)} flag exchanges in three modes")


if __name__ == "__main__":
    main()
