#!/usr/bin/env python3
"""Compile single-warp PTX MMAs offline and replay with guarded NumPy oracles.

The arithmetic uses small exact integers. Sparse inputs vary by row, K group,
and lane. The reference scatters into an ordinary dense matrix before matmul
so the expected result does not depend on the simulator's fragment code.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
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
from semu.tests.matrix_fragments import BITS, FP8, SMALL, fragment, sparsify  # noqa: E402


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
    xor: bool = False
    saturate: bool = False
    scale_kind: str = ""
    scale_bytes: tuple[int, int] = (0, 0)
    scale_threads: tuple[int, int] = (1, 1)
    metadata_id: int = 0

    @property
    def selector_name(self):
        if not self.scales:
            return f".metadata{self.metadata_id}"
        a, b = self.scale_bytes
        ta, tb = self.scale_threads
        return f".a{a}t{ta}.b{b}t{tb}"

    @property
    def opcode(self):
        sp = (".sp" if self.arch == 90 else ".sp::ordered_metadata") if self.sparse else ""
        kind = ""
        if self.scales:
            kind = f".kind::{self.scale_kind}.block_scale.scale_vec::{self.scales}X"
        elif self.arch == 120 and self.a.startswith("e") and self.k >= 32:
            kind = ".kind::f8f6f4"
        binary = ""
        if self.a == "b1":
            binary = ".xor.popc" if self.xor else ".and.popc"
        if self.saturate:
            kind += ".satfinite"
        scale = f".{self.scale_type}" if self.scales else ""
        return (f"mma{sp}.sync.aligned.m{self.m}n8k{self.k}.row.col{kind}."
                f"{self.d}.{self.a}.{self.b}.{self.d}{binary}{scale}")


def cases(arch):
    for ty, sparse, depth in product(("tf32", "bf16", "f16"), (False, True), (8, 16)):
        k = depth * (1 + sparse) // (2 if ty == "tf32" else 1)
        for dst in (("f32", "f16") if ty == "f16" else ("f32",)):
            yield Case(arch, 16, k, ty, ty, dst, sparse)
    for bits in (8, 4):
        half_k = 128 // bits
        for a, b in product((f"s{bits}", f"u{bits}"), repeat=2):
            for m, k in ((8, half_k), (16, half_k), (16, 2 * half_k)):
                yield Case(arch, m, k, a, b, "s32")
                if m == 16:
                    yield Case(arch, m, k * 2, a, b, "s32", sparse=True)
            yield Case(arch, 16, 2 * half_k, a, b, "s32", saturate=True)
    for m, k in ((8, 4), (16, 4), (16, 8), (16, 16)):
        yield Case(arch, m, k, "f64", "f64", "f64")
    for m, k in ((8, 128), (16, 128), (16, 256)):
        for xor in (False, True):
            yield Case(arch, m, k, "b1", "b1", "s32", xor=xor)
    for a, b in product(FP8 + (SMALL if arch == 120 else ()), repeat=2):
        for k in ((16, 32, 64) if a in FP8 and b in FP8 else (32, 64)):
            for dst in ("f32", "f16"):
                if k == 64 and dst == "f16" and arch != 120:
                    continue  # Sparse FP8 -> F16 requires the SM120 kind above.
                yield Case(arch, 16, k, a, b, dst, k == 64)
    if arch == 120:
        for sparse in (False, True):
            for a, b in product(FP8 + SMALL, repeat=2):
                yield Case(arch, 16, 64 if sparse else 32, a, b, "f32", sparse, 1,
                           scale_kind="mxf8f6f4", scale_bytes=(1, 2))
            for kind, groups, ty in (("mxf4", 2, "ue8m0"), ("mxf4nvf4", 2, "ue8m0"),
                                     ("mxf4nvf4", 4, "ue8m0"), ("mxf4nvf4", 4, "ue4m3")):
                yield Case(arch, 16, 128 if sparse else 64, "e2m1", "e2m1", "f32",
                           sparse, groups, ty, scale_kind=kind,
                           scale_bytes=(2 if groups == 2 else 0, 0))


def selector_cases(arch):
    """Sweep every encoded slot, keeping one 1X format pair per sparsity."""
    for case in cases(arch):
        if case.scales:
            if case.scales == 1 and (case.a, case.b) != ("e2m1", "e3m2"):
                continue
            offsets = range(0, 4, case.scales)
            for a, b, ta, tb in product(offsets, offsets, range(2), range(4)):
                yield replace(case, scale_bytes=(a, b), scale_threads=(ta, tb))
        elif case.sparse:
            bits = BITS[case.a]
            # A selector advances by a whole fragment of metadata within
            # the lane quad. The regular suite already exercises selector 0.
            width = case.k * bits // (128 if bits <= 8 else 256)
            for slot in range(1, 4 // width):
                yield replace(case, metadata_id=slot)


def accumulator(x, ty):
    dtype = {"f16": np.float16, "f32": np.float32, "s32": np.int32, "f64": np.float64}[ty]
    return x.astype(dtype).reshape(-1, 8, 4, 2).transpose(1, 2, 0, 3).reshape(32, -1)


def scale_values(x, case, operand, rng):
    # PTX §9.7.16.1.3. Select a thread pair for A and a lane for B.
    # Leave unrelated bytes zero to catch selector errors.
    exponent = rng.integers(-1, 2, (len(x), case.scales))
    encoded = 127 + exponent if case.scale_type == "ue8m0" else 0x38 + exponent * 8
    byte = case.scale_bytes[operand]
    words = (encoded << (8 * (byte + np.arange(case.scales)))).sum(axis=1)
    lanes = np.zeros((8, 4), dtype=np.uint32)
    thread = case.scale_threads[operand]
    if operand == 0:
        lanes[:, 2 * thread:2 * thread + 2] = words.reshape(2, 8).T
    else:
        lanes[:, thread] = words
    values = np.ldexp(x.astype(np.float32), np.repeat(exponent, case.k // case.scales, axis=1))
    return values, lanes.reshape(32, 1)


def inputs(case):
    rng = np.random.default_rng(694)

    def matrix(ty, m, k):
        lo, hi = {"b1": (0, 2), "u8": (0, 256), "s8": (-128, 128),
                  "u4": (0, 16), "s4": (-8, 8)}.get(ty, (-4, 5))
        return rng.integers(lo, hi, (m, k), np.int32)

    a = matrix(case.a, case.m, case.k // 2 if case.sparse else case.k)
    b = matrix(case.b, 8, case.k)
    c = rng.integers(-1, 3, (case.m, 8), np.int32)
    if case.saturate:
        # Widen C before adding the dot product so the oracle never
        # wraps around at either end of the finite S32 interval.
        c = rng.choice((0x7fffffff, -0x80000000), (case.m, 8)).astype(np.int64)
    a_type, b_type = ("fp4", "fp4") if case.scales >= 2 else (case.a, case.b)
    raw = {"a": fragment(a, a_type), "b": fragment(b, b_type),
           "c": accumulator(c, case.d)}
    if case.sparse:
        a, raw["e"] = sparsify(a, a_type, rng, case.metadata_id)
    a = a.reshape(case.m, case.k)
    if case.scales:
        a, raw["sa"] = scale_values(a, case, 0, rng)
        b, raw["sb"] = scale_values(b, case, 1, rng)
    dot = (a @ b.T if not case.xor else
           np.sum(a[:, None, :] ^ b[None, :, :], axis=-1))
    result = dot + c
    if case.saturate:
        result = np.clip(result, -0x80000000, 0x7fffffff)
    raw["d"] = accumulator(result, case.d)
    return raw


def ptx(case, raw, *, one_warp_per_cta=False):
    params = ", ".join(f".param .u64 {key}" for key in raw)
    version = "9.1" if case.scale_kind == "mxf4nvf4" and case.scale_type == "ue8m0" else "8.8"
    lines = [f".version {version}", f".target sm_{case.arch}a", ".address_size 64",
             f".visible .entry probe({params}) {{", ".reg .u32 %i;",
             f".reg .u64 %p<{len(raw)}>;", "mov.u32 %i, %tid.x;"]
    if one_warp_per_cta:
        lines.extend([".reg .u32 %block;", "mov.u32 %block, %ctaid.x;",
                      "mad.lo.u32 %i, %block, 32, %i;"])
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
    suffix = f", %e0, {case.metadata_id}" if case.sparse else ""
    if case.scales:
        a, b = case.scale_bytes
        ta, tb = case.scale_threads
        suffix += f", %sa0, {{{a},{ta}}}, %sb0, {{{b},{tb}}}"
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
    parser.add_argument("--selectors", action="store_true",
                        help="sweep scale bytes, thread IDs and sparse metadata slots")
    parser.add_argument("--ptxas", default="ptxas")
    parser.add_argument("--keep", type=Path, help="save PTX, cubin and guarded replay files")
    args = parser.parse_args()
    enumerate_cases = selector_cases if args.selectors else cases
    failures = total = 0
    with tempfile.TemporaryDirectory(prefix="semu-mma-") as tmp:
        for arch in args.arch or (90, 100, 120):
            for case in enumerate_cases(arch):
                label = case.opcode + (case.selector_name if args.selectors else "")
                if not re.search(args.filter, label):
                    continue
                path = (args.keep or Path(tmp)) / f"sm{arch}" / label
                compile_case(case, path, args.ptxas)
                for mode in args.mode or ("precise",):
                    total += 1
                    try:
                        replay(args.cli, path, mode, extra=["--instruction-limit=3000"])
                    except (AssertionError, RuntimeError, subprocess.TimeoutExpired) as error:
                        failures += 1
                        print(f"FAIL sm{arch} {mode} {label} {error}", flush=True)
    print(f"{total - failures}/{total} offline PTX matrix replays matched")
    if failures or total == 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
