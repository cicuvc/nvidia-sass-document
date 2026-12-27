#!/usr/bin/env python3
"""Check an unmodified SM100 test_scatter_pipeline dump against integer FDA.

The upstream reference uses a CPU half GEMM and can differ in cancellation
cases. Recompute every accumulator from the saved input tensors, then check
both the original capture and a fresh replay with the new expected image.
"""

import argparse
from pathlib import Path
import struct
import sys
import tempfile

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tests.matrix_precision import reference  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


def make_reference(path, dest):
    launch = Launch.load(path)
    if launch.arch != 100 or launch.kernel != "matmul_kernel_persistent_scatter":
        raise ValueError("expected the SM100 scatter pipeline kernel")
    a_offset, b_offset, c_offset, m, n, k = struct.unpack_from("<QQQIII", bytes.fromhex(launch.params))
    sizes = ((a_offset, 2 * m * k), (b_offset, 2 * n * k), (c_offset, 2 * m * n))
    if (m, n, k) != (1024, 1024, 1024) or [tuple(s) for s in launch.segments[:3]] != list(sizes):
        raise ValueError("expected the three contiguous FP16 matrices from Triton 3.7.1")

    initial = (path / "initial.bin").read_bytes()
    a = np.frombuffer(initial, "<f2", m * k, a_offset).reshape(m, k)
    b = np.frombuffer(initial, "<f2", n * k, b_offset).reshape(n, k)
    # Each K=32 loop tile is two K=16 accumulator updates. Promote before
    # multiplying and use short row strips to bound temporary storage.
    a64, b64 = a.astype(np.float64), b.astype(np.float64)
    expected = np.empty((m, n), dtype="<f2")
    for row in range(0, m, 8):
        tile = slice(row, row + 8)
        expected[tile] = reference(a64[tile], b64, depth=16, emin=-14)

    arena = Arena()
    arena.before = bytearray(initial)
    arena.expected = arena.before.copy()
    arena.expected[c_offset:c_offset + expected.nbytes] = expected.tobytes()
    launch.save(dest, (path / "kernel.cubin").read_bytes(), arena)

    captured = np.fromfile(path / "expected.bin", "<f2", m * n, offset=c_offset).reshape(m, n)
    differing = np.count_nonzero(captured.view("<u2") != expected.view("<u2"))
    # Use the upstream CPU reference and half-precision assertion tolerances
    # only for reporting. The replay checks every nonscratch byte.
    cpu = torch.from_numpy(a.copy()) @ torch.from_numpy(b.copy()).T
    passed = torch.isclose(torch.from_numpy(captured), cpu, rtol=1e-3, atol=1e-5)
    print(f"{m*n} outputs, CPU GEMM outside tolerance={(~passed).sum().item()}, "
          f"captured vs FDA bit differences={differing}")
    return differing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path, help="numbered --semu-dump directory")
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--mode", choices=("precise", "mechanism"), action="append")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-scatter-") as tmp:
        case = Path(tmp)
        differing = make_reference(args.case, case)
        for mode in args.mode or ["precise"]:
            replay(args.cli, case, mode, ["--instruction-limit=100000000"], timeout=360)
            print(f"PASS {mode} against independent FDA image")
    return int(differing != 0)


if __name__ == "__main__":
    sys.exit(main())
