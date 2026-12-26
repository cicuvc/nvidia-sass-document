#!/usr/bin/env python3
"""Compile single-warp PTX MMAs offline and replay with guarded NumPy oracles.

The arithmetic uses small exact integers. Sparse inputs vary by row, K group,
and lane. The reference scatters into an ordinary dense matrix before matmul
so the expected result does not depend on the simulator's fragment code.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402

BITS = {"f16": 16, "bf16": 16, "tf32": 32, "f64": 64,
        "s8": 8, "u8": 8, "b1": 1, "fp4": 4,
        "e4m3": 8, "e5m2": 8, "e3m2": 8, "e2m3": 8, "e2m1": 8}
FP8 = ("e4m3", "e5m2")
SMALL = ("e2m1", "e2m3", "e3m2")


@dataclass(frozen=True)
class Case:
    arch: int
    m: int
    k: int
    a: str
    b: str
    d: str
    sparse: bool = False
    scales: int = 0
    scale_type: str = "ue8m0"

    @property
    def scale_bytes(self):
        return {1: (1, 2), 2: (2, 0), 4: (0, 0)}[self.scales]

    @property
    def opcode(self):
        sp = (".sp" if self.arch == 90 else ".sp::ordered_metadata") if self.sparse else ""
        kind = ""
        if self.scales:
            name = {1: "mxf8f6f4", 2: "mxf4", 4: "mxf4nvf4"}[self.scales]
            kind = f".kind::{name}.block_scale.scale_vec::{self.scales}X"
        elif self.arch == 120 and self.a.startswith("e") and self.k >= 32:
            kind = ".kind::f8f6f4"
        binary = ".and.popc" if self.a == "b1" else ""
        scale = f".{self.scale_type}" if self.scales else ""
        return (f"mma{sp}.sync.aligned.m{self.m}n8k{self.k}.row.col{kind}."
                f"{self.d}.{self.a}.{self.b}.{self.d}{binary}{scale}")


def cases(arch):
    for ty, sparse, depth in product(("tf32", "bf16", "f16"), (False, True), (8, 16)):
        k = depth * (1 + sparse) // (2 if ty == "tf32" else 1)
        for dst in (("f32", "f16") if ty == "f16" else ("f32",)):
            yield Case(arch, 16, k, ty, ty, dst, sparse)
    for a, b in product(("s8", "u8"), repeat=2):
        for m, k in ((8, 16), (16, 16), (16, 32)):
            yield Case(arch, m, k, a, b, "s32")
            if m == 16:
                yield Case(arch, m, k * 2, a, b, "s32", True)
    for m, k in ((8, 4), (16, 4), (16, 8), (16, 16)):
        yield Case(arch, m, k, "f64", "f64", "f64")
    for m, k in ((8, 128), (16, 128), (16, 256)):
        yield Case(arch, m, k, "b1", "b1", "s32")
    for a, b in product(FP8 + (SMALL if arch == 120 else ()), repeat=2):
        for k in ((16, 32, 64) if a in FP8 and b in FP8 else (32, 64)):
            for dst in ("f32", "f16"):
                if k == 64 and dst == "f16" and arch != 120:
                    continue  # Sparse FP8 -> F16 requires the SM120 kind above.
                yield Case(arch, 16, k, a, b, dst, k == 64)
    if arch == 120:
        for sparse in (False, True):
            for a, b in (("e4m3", "e5m2"), ("e2m1", "e3m2"), ("e2m3", "e4m3")):
                yield Case(arch, 16, 64 if sparse else 32, a, b, "f32", sparse, 1)
            for groups, ty in ((2, "ue8m0"), (4, "ue8m0"), (4, "ue4m3")):
                yield Case(arch, 16, 128 if sparse else 64, "e2m1", "e2m1", "f32",
                           sparse, groups, ty)


def encode(x, ty):
    if ty == "bf16":
        return x.astype(np.float32).view(np.uint32) >> 16
    if ty == "f16":
        return x.astype(np.float16).view(np.uint16)
    if ty == "f64":
        return x.astype(np.float64).view(np.uint64)
    if ty == "tf32":
        return x.astype(np.float32).view(np.uint32)
    if ty in ("s8", "u8", "b1"):
        return x.astype(np.uint8)
    if ty == "fp4":
        return encode(x, "e2m1") >> 2
    # FP6 uses bits 5:0, FP4 uses bits 5:2 in each byte-sized container.
    codes = {"e4m3": (0, 0x38, 0x40, 0x44, 0x48), "e5m2": (0, 0x3c, 0x40, 0x42, 0x44),
             "e3m2": (0, 12, 16, 18, 20), "e2m3": (0, 8, 16, 20, 24),
             "e2m1": (0, 8, 16, 20, 24)}
    return np.take(codes[ty], np.abs(x)) | np.where(x < 0, 32 if ty in SMALL else 128, 0)


def fragment(x, ty):
    # PTX MMA A/B layouts. Group by logical row (or column for B),
    # then distribute consecutive register words across a four-lane group.
    rows = len(x)
    bits = BITS[ty]
    packed = max(1, 32 // bits)
    elements = encode(x, ty).reshape(rows, -1, packed).astype(np.uint64)
    shift = np.arange(packed, dtype=np.uint64) * bits
    raw = (elements << shift).sum(axis=2).astype(np.uint64 if bits == 64 else np.uint32)
    return raw.reshape(rows // 8, 8, -1, 4).transpose(1, 3, 2, 0).reshape(32, -1)


def accumulator(x, ty):
    dtype = {"f16": np.float16, "f32": np.float32, "s32": np.int32, "f64": np.float64}[ty]
    return x.astype(dtype).reshape(-1, 8, 4, 2).transpose(1, 2, 0, 3).reshape(32, -1)


def sparsify(a, ty, rng):
    # PTX §9.7.16.6.2, selector 0. A random valid position in each
    # pair (TF32) or two positions in each quartet (all other types).
    m, retained = a.shape
    tf32 = ty == "tf32"
    width = 2 if tf32 else 8 if ty == "fp4" else 4
    groups = retained * 2 // width
    codes = (4, 14) if tf32 else (4, 8, 12, 9, 13, 14)
    meta = rng.choice(codes, (m, groups))
    dense = np.zeros((m, groups, width), dtype=a.dtype)
    row = np.arange(m)[:, None]
    col = np.arange(groups)
    if tf32:
        dense[row, col, (meta == 14).astype(int)] = a
    elif ty == "fp4":
        # Each metadata position selects an adjacent pair.
        for j in range(4):
            index = (meta >> (2 * (j // 2))) & 3
            dense[row, col, 2 * index + j % 2] = a[:, j::4]
    else:
        dense[row, col, meta & 3] = a[:, ::2]
        dense[row, col, meta >> 2] = a[:, 1::2]

    # Two rows share each metadata word for f16/bf16/tf32. For bytes
    # the two rows occupy consecutive lanes within each quad.
    per_word = 8 if BITS[ty] <= 8 else 4
    words = (meta.reshape(m, -1, per_word) << (4 * np.arange(per_word))).sum(axis=2)
    lanes = np.zeros((8, 4), dtype=np.uint32)
    if per_word == 8:
        lanes[:, :2 * words.shape[1]] = words.reshape(2, 8, -1).transpose(1, 2, 0).reshape(8, -1)
    else:
        lanes[:, :words.shape[1]] = words[:8] | (words[8:] << 16)
    return dense, lanes.reshape(32, 1)


def scale_values(x, case, operand, rng):
    # PTX §9.7.16.1.3. Select the upper thread pair for A and lane
    # one for B. Leave unrelated bytes zero to catch selector errors.
    exponent = rng.integers(-1, 2, (len(x), case.scales))
    encoded = 127 + exponent if case.scale_type == "ue8m0" else 0x38 + exponent * 8
    byte = case.scale_bytes[operand]
    words = (encoded << (8 * (byte + np.arange(case.scales)))).sum(axis=1)
    lanes = np.zeros((8, 4), dtype=np.uint32)
    if operand == 0:
        lanes[:, 2:] = words.reshape(2, 8).T
    else:
        lanes[:, 1] = words
    values = np.ldexp(x.astype(np.float32), np.repeat(exponent, case.k // case.scales, axis=1))
    return values, lanes.reshape(32, 1)


def inputs(case):
    rng = np.random.default_rng(694)

    def matrix(ty, m, k):
        lo, hi = {"b1": (0, 2), "u8": (0, 5)}.get(ty, (-4, 5))
        return rng.integers(lo, hi, (m, k), np.int32)

    a = matrix(case.a, case.m, case.k // 2 if case.sparse else case.k)
    b = matrix(case.b, 8, case.k)
    c = rng.integers(-1, 3, (case.m, 8), np.int32)
    a_type, b_type = ("fp4", "fp4") if case.scales >= 2 else (case.a, case.b)
    raw = {"a": fragment(a, a_type), "b": fragment(b, b_type),
           "c": accumulator(c, case.d)}
    if case.sparse:
        a, raw["e"] = sparsify(a, a_type, rng)
    a = a.reshape(case.m, case.k)
    if case.scales:
        a, raw["sa"] = scale_values(a, case, 0, rng)
        b, raw["sb"] = scale_values(b, case, 1, rng)
    raw["d"] = accumulator(a @ b.T + c, case.d)
    return raw


def ptx(case, raw):
    params = ", ".join(f".param .u64 {key}" for key in raw)
    version = "9.1" if case.scales == 4 and case.scale_type == "ue8m0" else "8.8"
    lines = [f".version {version}", f".target sm_{case.arch}a", ".address_size 64",
             f".visible .entry probe({params}) {{", ".reg .u32 %i;",
             f".reg .u64 %p<{len(raw)}>;", "mov.u32 %i, %tid.x;"]
    operands = {}
    stores = []
    for idx, (key, data) in enumerate(raw.items()):
        dtype = "f64" if case.d == "f64" else (
            case.d if case.d != "f16" and key in "cd" else "b32")
        size = 8 if dtype == "f64" else 4
        stride = data.nbytes // 32
        count = stride // size
        lines.extend([f".reg .{dtype} %{key}<{count}>;", f"ld.param.u64 %p{idx}, [{key}];",
                      f"mad.wide.u32 %p{idx}, %i, {stride}, %p{idx};"])
        regs = [f"%{key}{j}" for j in range(count)]
        operands[key] = "{" + ",".join(regs) + "}"
        for j, reg in enumerate(regs):
            location = f"[%p{idx}+{size * j}]"
            if key == "d":
                stores.append(f"st.global.{dtype} {location}, {reg};")
            else:
                lines.append(f"ld.global.{dtype} {reg}, {location};")
    suffix = ", %e0, 0" if case.sparse else ""
    if case.scales:
        a, b = case.scale_bytes
        suffix += f", %sa0, {{{a},1}}, %sb0, {{{b},1}}"
    lines.append(case.opcode + " " + ", ".join(operands[k] for k in "dabc") + suffix + ";")
    return "\n".join(lines + stores + ["ret;", "}", ""])


def compile_case(case, directory, ptxas="ptxas"):
    directory.mkdir(parents=True, exist_ok=True)
    raw = inputs(case)
    text = directory / "kernel.ptx"
    text.write_text(ptx(case, raw))
    blob = directory / "kernel.cubin"
    subprocess.run([ptxas, f"-arch=sm_{case.arch}a", str(text), "-o", str(blob)], check=True)
    arena = Arena()
    params = bytearray()
    for key, value in raw.items():
        data = value.tobytes()
        ptr = arena.buffer(b"\xa9" * len(data), data) if key == "d" else arena.buffer(data)
        params.extend(struct.pack("<Q", ptr.offset))
    launch = Launch(case.arch, "probe", (1, 1, 1), (32, 1, 1), (1, 1, 1), 0,
                    params.hex(), arena.segments, len(arena.before))
    launch.save(directory, blob.read_bytes(), arena)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--arch", type=int, choices=(90, 100, 120), action="append")
    parser.add_argument("--mode", choices=("precise", "fast", "mechanism"), action="append")
    parser.add_argument("--filter", default="", help="regular expression over PTX opcodes")
    parser.add_argument("--ptxas", default="ptxas")
    parser.add_argument("--keep", type=Path, help="save PTX, cubin and guarded replay files")
    args = parser.parse_args()
    failures = total = 0
    with tempfile.TemporaryDirectory(prefix="semu-mma-") as tmp:
        for arch in args.arch or (90, 100, 120):
            for case in cases(arch):
                if not re.search(args.filter, case.opcode):
                    continue
                path = (args.keep or Path(tmp)) / f"sm{arch}" / case.opcode
                compile_case(case, path, args.ptxas)
                for mode in args.mode or ("precise",):
                    total += 1
                    try:
                        replay(args.cli, path, mode, extra=["--instruction-limit=3000"])
                    except (AssertionError, RuntimeError, subprocess.TimeoutExpired) as error:
                        failures += 1
                        print(f"FAIL sm{arch} {mode} {case.opcode} {error}", flush=True)
    print(f"{total - failures}/{total} offline PTX matrix replays matched")
    if failures or total == 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
