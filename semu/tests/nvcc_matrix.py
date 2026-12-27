#!/usr/bin/env python3
"""Offline replay of CUDA C++ and PTX matrix probes for SM90, SM100 and SM120.

Only nvcc --cubin runs. Probe host programs are never linked or executed.
NumPy references include untouched WMMA leading-dimension padding and
guard columns in the B200 weight-stationary tests.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from itertools import chain, product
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
from semu.tests.wgmma_cases import PIPELINES  # noqa: E402
from semu.tests import wmma_cases  # noqa: E402
from semu.tests.tcgen05_cases import kinds, sparse_weight_stationary, views  # noqa: E402


@dataclass(frozen=True)
class Probe:
    source: str
    symbol: str
    threads: int
    expected: np.ndarray
    inputs: tuple = ()
    suffix: str = ""
    cluster: int = 1
    grid: tuple[int, int, int] | None = None
    shared: int = 65536

    def save(self, directory, blob, arch):
        arena = Arena()
        ref = self.expected.tobytes()
        ptr = arena.buffer(b"\x6d" * len(ref), ref)
        params = bytearray(struct.pack("<Q", ptr.offset))
        for value in self.inputs:
            if isinstance(value, np.ndarray):
                params.extend(struct.pack("<Q", arena.buffer(value.tobytes()).offset))
            else:
                params.extend(struct.pack("<i", value))
        dims = (self.cluster, 1, 1)
        launch = Launch(arch, self.symbol, self.grid or dims, (self.threads, 1, 1), dims,
                        self.shared, params.hex(), arena.segments, len(arena.before))
        launch.save(directory, blob, arena)


def bf16(values):
    raw = values.astype(np.float32).view(np.uint32)
    return ((raw + 0x7fff + ((raw >> 16) & 1)) & 0xffff0000).view(np.float32)


def weight_stationary(m, n, pattern, mode):
    # Match aval(), bval() and the independent host check in
    # tests/tcgen05_ws_behavior.cu. BF16 rounding matters at N=256.
    row, col, k = np.arange(m)[:, None], np.arange(n)[None, :], np.arange(16)
    if pattern:
        a = (row * 3 + k * 5) % 7 - 3
        b = (col * 5 + k[:, None] * 3) % 9 - 4
    else:
        a = (row + 1) * (k == 0) + (k == 1)
        b = 256 * (k[:, None] == 0) + (col + 1) * (k[:, None] == 1)
    dots = [bf16(a) @ bf16(b * i) for i in range(1, 5)]
    if mode < 2:
        result = dots[0] + mode * 7
    elif mode == 2:
        result = 2 * dots[0]
    elif mode < 7:
        result = 3 * dots[mode - 3]
    else:
        result = 3 * sum(dots)
    width = m * n // 128
    out = np.full((128, 256), 7, np.float32)
    out[:, :width] = result.reshape(m, -1, width).transpose(1, 0, 2).reshape(128, width)
    return Probe("tcgen05_ws_behavior", "_Z5probePfiiii", 128, out,
                 (m, n, pattern, mode), f"_{m}_{n}_{pattern}_{mode}")


def hopper():
    for name in ("hgmma_single", "hgmma_accumulate", "wgmma_pipe"):
        half = name == "wgmma_pipe"
        source = "wgmma_test" if half else "hgmma_bf16_test"
        a, b = (np.full(length, 0x3c00 if half else 0x3f80, np.uint16)
                for length in (1024, 256))
        ref = np.full((128, 8), 16 if name == "hgmma_single" else 32, np.float32)
        yield Probe(source, name, 128, ref, (a, b))
    for pipeline in PIPELINES:
        expected, inputs = pipeline.vectors()
        yield Probe("wgmma_matrix", pipeline.name, 128, expected, inputs)


def paired_tiles():
    # UTCCP copies a 128x256-bit tile per CTA, with each K-half in its
    # own contiguous 128x128-bit region of shared memory.
    rank = np.arange(2, dtype=np.uint32)[:, None, None]
    row = np.arange(128, dtype=np.uint32)[None, :, None]
    col = np.arange(8, dtype=np.uint32)[None, None, :]
    copy = 0x51000000 | (rank << 16) | (col // 4 * 512 + row * 4 + col % 4)
    yield Probe("tcgen05_pair", "pair_copy", 128, copy, cluster=2)
    a = np.repeat([1, 2], 128)[:, None] * np.ones((256, 16), np.float32)
    b = np.ones((16, 16), np.float32) * np.repeat([3, 4], 8)[None, :]
    yield Probe("tcgen05_pair", "pair_mma", 128, (a @ b).astype(np.float32), cluster=2)


def blackwell(all_ws, all_pairs):
    slots = np.tile(np.array([0, 32], np.uint32), (2, 32, 1))
    yield Probe("tcgen05_pair", "pair_allocate", 32, slots, cluster=2)
    yield from paired_tiles()

    for symbol, suffix, expected, args in chain(
            kinds(), kinds(rows=64), views(), sparse_weight_stationary(all_ws)):
        yield Probe("tcgen05_kinds", symbol, 128, expected, args, suffix)
    for symbol, suffix, expected, args in chain(
            kinds(2, 64, all_pairs=all_pairs), kinds(2, 128, all_pairs=all_pairs), views(2)):
        yield Probe("tcgen05_kinds", symbol, 128, expected, args, suffix, cluster=2)
    for warps in (2, 4, 5):
        yield Probe("tcgen05_alloc_multiwarp", "alloc_multi_v2_ref", 32 * warps,
                    np.zeros(warps, np.uint32), suffix=f"_w{warps}")
    for count in (1, 2, 4, 8, 16, 32, 64, 128):
        lane = np.arange(32, dtype=np.uint32)
        expected = 0x51000000 | np.minimum(lane + count, 31)
        yield Probe("tcgen05_shift_bare_correctness", f"shift_{count}", 32, expected)
    for name, threads in (("cp_runtime", 128), ("shift_runtime", 32), ("shift_warp_runtime", 128)):
        tid = np.arange(threads, dtype=np.uint32)[:, None]
        col = np.arange(8, dtype=np.uint32)[None, :]
        if name == "cp_runtime":
            expected = 0xc0000000 | (4 * tid + col)
        else:
            shifted = np.minimum(tid + 1, tid // 32 * 32 + 31)
            expected = (0x10000000 if threads == 32 else 0x20000000) | (shifted << 8) | col
        yield Probe("tcgen05_cp_shift_runtime", name, threads, expected)

    # Template arguments are A-in-TMEM, source erasure, and collector
    # operation. A repeats the identity, exposing the whole B matrix.
    for tmem, erased, reuse in product(range(2), range(2), range(3)):
        symbol = f"_Z5probeILb{tmem}ELb{erased}ELi{reuse}EEvPf"
        expected = np.zeros((128, 256), np.float32)
        if not erased:
            k = np.arange(128)[:, None] % 16
            expected[:] = (1 + (np.arange(256)[None, :] * 7 + k * 3) % 31) / 16
        yield Probe("tcgen05_as_retention", symbol, 128, expected)

    shapes = ((32, 64, 0, 0), (64, 128, 1, 4), (128, 256, 1, 7))
    if all_ws:
        shapes = product((32, 64, 128), (64, 128, 256), range(2), range(8))
    for shape in shapes:
        yield weight_stationary(*shape)


def probes(arch, all_ws, all_pairs=False):
    for case in wmma_cases.CASES:
        yield Probe("wmma_matrix", case.name, 128, *case.arrays(), grid=(2, 2, 1), shared=0)
    if arch == 90:
        yield from hopper()
    elif arch == 100:
        yield from blackwell(all_ws, all_pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--arch", type=int, choices=(90, 100, 120), action="append")
    parser.add_argument("--mode", choices=("precise", "fast", "mechanism"), action="append")
    parser.add_argument("--filter", default="", help="regular expression over probe paths")
    parser.add_argument("--nvcc", default="nvcc")
    parser.add_argument("--all-ws", action="store_true", help="all 144 dense and 120 sparse WS combinations")
    parser.add_argument("--all-pairs", action="store_true", help="all 92 paired CTA MMA layouts")
    parser.add_argument("--keep", type=Path, help="save cubins and guarded replay files")
    args = parser.parse_args()
    failures = total = 0
    with tempfile.TemporaryDirectory(prefix="semu-nvcc-") as tmp:
        for arch in args.arch or (90, 100, 120):
            compiled = {}
            for probe in probes(arch, args.all_ws, args.all_pairs):
                key = f"sm{arch}/{probe.source}/{probe.symbol}{probe.suffix}"
                if not re.search(args.filter, key):
                    continue
                if probe.source not in compiled:
                    output = Path(tmp) / f"{probe.source}.cubin"
                    source = ROOT / "tests" / f"{probe.source}.cu"
                    if probe.source in ("tcgen05_pair", "tcgen05_kinds"):
                        source = Path(__file__).with_name(f"{probe.source}.cu")
                    if probe.source in ("wmma_matrix", "wgmma_matrix"):
                        source = output.with_suffix(".cu")
                        code = (wmma_cases.source() if probe.source == "wmma_matrix"
                                else "\n".join(case.cuda() for case in PIPELINES))
                        source.write_text(code)
                        if args.keep:
                            args.keep.mkdir(parents=True, exist_ok=True)
                            (args.keep / source.name).write_bytes(source.read_bytes())
                    subprocess.run([args.nvcc, "--cubin", "-std=c++20", "-O3", f"-arch=sm_{arch}a",
                                    str(source), "-o", str(output)], check=True)
                    compiled[probe.source] = output.read_bytes()
                path = (args.keep or Path(tmp)) / key
                probe.save(path, compiled[probe.source], arch)
                for mode in args.mode or ("precise",):
                    total += 1
                    try:
                        replay(args.cli, path, mode, extra=["--instruction-limit=150000"])
                    except (AssertionError, RuntimeError, subprocess.TimeoutExpired) as error:
                        failures += 1
                        print(f"FAIL {mode} {key} {error}", flush=True)
    print(f"{total - failures}/{total} nvcc matrix replays matched")
    if failures or total == 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
