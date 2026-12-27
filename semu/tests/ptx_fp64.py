"""Replay the same 64-lane inputs captured on H100 and GB202 using ptxas."""
import argparse
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


def ptx(arch):
    return f""".version 8.8
.target sm_{arch}
.address_size 64
.visible .entry probe(.param .b64 out) {{
    .reg .u64 %d;
    .reg .u32 %r;
    .reg .f64 %a, %b, %c, %v;
    .reg .f32 %s;
    ld.param.u64 %d, [out];
    mov.u32 %r, %tid.x;
    mad.wide.u32 %d, %r, 64, %d;
    ld.global.f64 %a, [%d];
    ld.global.f64 %b, [%d+8];
    ld.global.f64 %c, [%d+16];
    add.rn.f64 %v, %a, %b;
    st.global.f64 [%d+24], %v;
    mul.rn.f64 %v, %a, %b;
    st.global.f64 [%d+32], %v;
    fma.rn.f64 %v, %a, %b, %c;
    st.global.f64 [%d+40], %v;
    cvt.rn.f32.f64 %s, %a;
    st.global.f32 [%d+48], %s;
    ld.global.f32 %s, [%d];
    cvt.f64.f32 %v, %s;
    st.global.f64 [%d+56], %v;
    ret;
}}
"""


def prepare(arch, ptxas, directory):
    source = directory / f"sm{arch}.ptx"
    source.write_text(ptx(arch))
    cubin = source.with_suffix(".cubin")
    subprocess.run([ptxas, f"-arch=sm_{arch}", source, "-o", cubin], check=True)
    measurements = Path(__file__).with_name("data") / "fp64_arithmetic.txt"
    rows = [struct.pack("<8Q", *(int(x, 16) for x in line.split()))
            for line in measurements.read_text().splitlines() if line and not line.startswith("#")]
    if len(rows) != 64:
        raise ValueError("incomplete FP64 capture")
    arena = Arena()
    base = arena.buffer(b"".join(row[:24] + bytes(40) for row in rows),
                        b"".join(rows), alignment=256)
    launch = Launch(arch, "probe", (1, 1, 1), (64, 1, 1), (1, 1, 1), 0,
                    struct.pack("<Q", base.offset).hex(), arena.segments, len(arena.before))
    launch.save(directory, cubin.read_bytes(), arena)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True)
    parser.add_argument("--ptxas", default="ptxas")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-dfp-") as tmp:
        for arch in (90, 100, 120):
            prepare(arch, args.ptxas, Path(tmp))
            replay(args.cli, tmp)
            replay(args.cli, tmp, "mechanism", ("--hazards=trap",))
            replay(args.cli, tmp, "fast", ("--fast-fallback=exceptional",))
            print(f"sm{arch} matched 64 lanes of FP64 arithmetic in three modes")


if __name__ == "__main__":
    main()
