#!/usr/bin/env python3
"""Small, reproducible SM120 tensor edge vectors. CPU replay by default.

Pass --gpu explicitly to run one 256-thread CTA and compare the raw D0
words from the first lane of each warp. The GPU buffer is 768 bytes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def vectors():
    pos, neg, nan = 0x7f800000, 0xff800000, 0x7fffffff
    yield "e5m2", 32, [
        (0x7c, 0xbc, 0, neg), (0xfc, 0xbc, 0, pos),
        (0x7c, 0x00, 0, nan), (0x7c, 0x3c, neg, nan),
        (0x7c, 0xfc, 0, neg), (0x7d, 0x3c, 0, nan),
        (0xbc, 0x7c, 0, neg), (0x7c, 0x3c, 0, pos),
    ]
    for fmt, one in (("e3m2", 12), ("e2m3", 8), ("e2m1", 8)):
        pads = (0, 64, 128, 192, 32, 1, 2, 3)
        words = [0x42000000] * 4 + [0xc2000000]
        words += ([0x42200000, 0x42400000, 0x42600000] if one == 12 else
                  [0x42100000, 0x42200000, 0x42300000])
        yield fmt, 32, [(one | pad, one, 0, out) for pad, out in zip(pads, words)]
    # Repeated products. The first three rows are 2^-127, 2^-149,
    # and 2^-150 before rounding to a single FP32 output.
    yield "bf16", 16, [
        (0x0080, 0x3d00, 0, 0x400000), (0x0080, 0x3200, 0, 1),
        (0x0080, 0x3180, 0, 0), (0x8080, 0x3180, 0, 0),
        (0x0001, 0x3f80, 0, 0x100000), (0, 0, 1, 1),
        (0, 0, 0x7fffff, 0x7fffff), (0x0080, 0x3d00, 0x80400000, 0),
    ]
    yield "tf32", 8, [
        (0x00800000, 0x3d800000, 0, 0x400000), (0x00800000, 0x32800000, 0, 1),
        (0x00800000, 0x32000000, 0, 0), (0x80800000, 0x32000000, 0, 0),
        (0x00002000, 0x3f800000, 0, 0x10000), (0, 0, 1, 1),
        (0, 0, 0x7fffff, 0x7fffff), (0x00800000, 0x3d800000, 0x80400000, 0),
    ]


def source(cases):
    lines = [
        ".version 8.8", ".target sm_120a", ".address_size 64",
        ".visible .entry probe(.param .u64 values) {",
        ".reg .u32 %t,%index,%lane; .reg .b32 %a,%b;",
        ".reg .pred %first;", ".reg .u64 %ptr;", ".reg .f32 %c,%d<4>;",
        "mov.u32 %t,%tid.x;", "shr.u32 %index,%t,5;", "and.b32 %lane,%t,31;",
        "setp.eq.u32 %first,%lane,0;", "ld.param.u64 %ptr,[values];",
        f"mad.wide.u32 %ptr,%index,{16 * len(cases)},%ptr;",
    ]
    for i, (fmt, k, _) in enumerate(cases):
        kind = ".kind::f8f6f4" if k == 32 else ""
        lines.extend([
            f"ld.global.b32 %a,[%ptr+{16 * i}];",
            f"ld.global.b32 %b,[%ptr+{16 * i + 4}];",
            f"ld.global.f32 %c,[%ptr+{16 * i + 8}];",
            f"mma.sync.aligned.m16n8k{k}.row.col{kind}.f32.{fmt}.{fmt}.f32 "
            "{%d0,%d1,%d2,%d3}, {%a,%a,%a,%a}, {%b,%b}, {%c,%c,%c,%c};",
            f"@%first st.global.f32 [%ptr+{16 * i + 12}],%d0;",
        ])
    return "\n".join(lines + ["ret;", "}", ""])


def launch_gpu(cubin, data):
    sys.path.insert(0, str(ROOT))
    from assembler import CudaModule
    module = CudaModule(cubin.read_bytes())
    address = module.devmem_alloc(len(data))
    try:
        module.device_write(address, data)
        module.launch("probe", grid=(1,), block=(256,), args=[address])
        module.synchronize()
        return module.device_read(address, len(data))
    finally:
        module.devmem_free(address)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--ptxas", default="ptxas")
    parser.add_argument("--gpu", action="store_true", help="run once on a visible SM120 GPU")
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    cases = list(vectors())
    data = bytearray()
    for warp in range(8):
        for _, k, inputs in cases:
            a, b, c, _ = inputs[warp]
            repeat = {32: 0x01010101, 16: 0x00010001, 8: 1}[k]
            data.extend(struct.pack("<4I", a * repeat, b * repeat, c, 0xdeadbeef))
    with tempfile.TemporaryDirectory(prefix="semu-tensor-") as tmp:
        folder = args.keep or Path(tmp)
        folder.mkdir(parents=True, exist_ok=True)
        ptx = folder / "probe.ptx"
        cubin = ptx.with_suffix(".cubin")
        ptx.write_text(source(cases))
        subprocess.run([args.ptxas, "-arch=sm_120a", str(ptx), "-o", str(cubin)], check=True)
        if args.gpu:
            out = launch_gpu(cubin, bytes(data))
        else:
            raw = subprocess.check_output([str(args.cli), "run", "--global=" + data.hex(),
                                           str(cubin), "probe", "1", "256"])
            out = bytes.fromhex(json.loads(raw)["global"])
    failed = False
    for i, (fmt, _, inputs) in enumerate(cases):
        words = [struct.unpack_from("<I", out, 16 * (w * len(cases) + i) + 12)[0]
                 for w in range(8)]
        expected = [case[-1] for case in inputs]
        print(fmt, " ".join(f"{word:08x}" for word in words))
        if words != expected:
            failed = True
            print("expected", " ".join(f"{word:08x}" for word in expected))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
