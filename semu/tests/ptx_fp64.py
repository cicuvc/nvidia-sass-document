"""Replay small FP64 captures from H100 and GB202 on three offline targets."""
import argparse
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


def arithmetic(arch):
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


def conversion_ops():
    for dst in ("f64", "s64", "u64", "f32", "f16", "bf16"):
        for direction in ("rn", "rm", "rp", "rz"):
            mode = direction + ("i" if dst in ("f64", "s64", "u64") else "")
            yield f"cvt.{mode}.{dst}.f64", int(dst[-2:]), "%a"
    yield "cvt.rzi.s32.f64", 32, "%a"
    yield "cvt.rzi.u32.f64", 32, "%a"
    yield "cvt.f64.f16", 64, "%h"
    yield "cvt.f64.bf16", 64, "%h"


def conversions(arch):
    code = [f""".version 8.8
.target sm_{arch}
.address_size 64
.visible .entry probe(.param .b64 out) {{
    .reg .u64 %d;
    .reg .u32 %r;
    .reg .b64 %a, %v64;
    .reg .b32 %v32;
    .reg .b16 %h, %v16;
    ld.param.u64 %d, [out];
    mov.u32 %r, %tid.x;
    mad.wide.u32 %d, %r, 256, %d;
    ld.global.b64 %a, [%d];
    ld.global.b16 %h, [%d];"""]
    for i, (op, width, src) in enumerate(conversion_ops(), start=1):
        code.append(f"    {op} %v{width}, {src};")
        code.append(f"    st.global.b{width} [%d+{8*i}], %v{width};")
    return "\n".join([*code, "    ret;", "}", ""])


def prepare(arch, ptxas, directory, kernel, lanes, stride, inputs, fields):
    source = directory / f"sm{arch}.ptx"
    source.write_text(kernel(arch))
    cubin = source.with_suffix(".cubin")
    subprocess.run([ptxas, f"-arch=sm_{arch}", source, "-o", cubin], check=True)
    measurements = Path(__file__).with_name("data") / f"fp64_{kernel.__name__}.txt"
    rows = [struct.pack(f"<{fields}Q", *(int(x, 16) for x in line.split())).ljust(stride, b"\0")
            for line in measurements.read_text().splitlines() if line and not line.startswith("#")]
    if len(rows) != lanes:
        raise ValueError("incomplete FP64 capture")
    arena = Arena()
    base = arena.buffer(b"".join(row[:inputs].ljust(stride, b"\0") for row in rows),
                        b"".join(rows), alignment=256)
    launch = Launch(arch, "probe", (1, 1, 1), (lanes, 1, 1), (1, 1, 1), 0,
                    struct.pack("<Q", base.offset).hex(), arena.segments, len(arena.before))
    launch.save(directory, cubin.read_bytes(), arena)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True)
    parser.add_argument("--ptxas", default="ptxas")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-dfp-") as tmp:
        for arch in (90, 100, 120):
            for capture in ((arithmetic, 64, 64, 24, 8), (conversions, 32, 256, 8, 29)):
                prepare(arch, args.ptxas, Path(tmp), *capture)
                replay(args.cli, tmp)
                replay(args.cli, tmp, "mechanism", ("--hazards=trap",))
                replay(args.cli, tmp, "fast", ("--fast-fallback=exceptional",))
            print(f"sm{arch} matched FP64 arithmetic and conversion captures in three modes")


if __name__ == "__main__":
    main()
