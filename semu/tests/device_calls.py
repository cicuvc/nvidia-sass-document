#!/usr/bin/env python3
"""Resolve CUDA device call sites in nvcc cubins without running on a GPU."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile


CU = r"""#include <cassert>
#include <cstdio>
extern "C" __global__ void check(int n) {
    int i = threadIdx.x;
    assert(i < n);
}
extern "C" __global__ void log_if(int n) {
    if (threadIdx.x == n) printf("x%d\n", n);
}
"""


def run(cli, cubin, kernel, n, mode):
    params = struct.pack("<I", n).hex()
    proc = subprocess.run([cli, "run", "--summary", f"--{mode}", f"--param-hex={params}",
                           cubin, kernel, "1", "4"], capture_output=True, text=True)
    if not proc.stdout:
        raise RuntimeError(proc.stderr)
    report = json.loads(proc.stdout)
    if n == 4:
        assert proc.returncode == 0 and "fault" not in report, report
        return
    fault = report["fault"]
    assert proc.returncode == 1 and fault["mnemonic"] == "CALL", fault
    if kernel == "check":
        assert "device assertion failed (i < n)" in fault["message"], fault
        assert "check.cu:5" in fault["message"] and "check(int)" in fault["message"], fault
        assert fault["active_mask"] == 0xc, fault
    else:
        assert "unsupported external function vprintf" in fault["message"], fault
        assert fault["active_mask"] == 0x4, fault


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True)
    parser.add_argument("--nvcc", default="nvcc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "check.cu"
        src.write_text(CU)
        cubin = src.with_suffix(".cubin")
        for arch in (90, 100, 120):
            subprocess.run([args.nvcc, f"-arch=sm_{arch}", "--cubin", src, "-o", cubin], check=True)
            for mode in ("precise", "fast", "mechanism"):
                for kernel in ("check", "log_if"):
                    for n in (4, 2):
                        run(args.cli, cubin, kernel, n, mode)
            print(f"sm{arch} assertion details, guarded externs and active lane masks matched")


if __name__ == "__main__":
    main()
