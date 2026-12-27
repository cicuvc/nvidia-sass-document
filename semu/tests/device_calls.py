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
extern "C" __global__ void greeting(int *out) {
    out[0] = printf("hello!\n");
}
extern "C" __global__ void line(int *out, int value, float f, const char *msg) {
    const auto i = threadIdx.x;
    out[blockIdx.x * blockDim.x + i] =
        printf("%u.%u %05d %.3f %#llx %p %s %%\n", blockIdx.x, i, value, f,
               0x123456789abcdefULL, msg, msg);
}
extern "C" __global__ void characters(int *out) {
    out[0] = printf("[%c%c%c] %4.2s %-#8x %#o %+.2e %#.4g %a\n",
                    0, 0xff, '"', "abcd", 9u, 15u, 1.25, 3., 1.5);
}
extern "C" __global__ void dynamic_string(int *out, const char *format, const char *message) {
    out[0] = printf(format, message);
}
extern "C" __global__ void dynamic_width(int *out, int width) {
    out[0] = printf("%*d", width, -17);
}
struct Label { char text[8]; };
extern "C" __global__ void windows(int *out, const __grid_constant__ Label label) {
    char local[] = "local";
    __shared__ char shared[4];
    shared[0] = 'a'; shared[1] = 'b'; shared[2] = 0;
    out[0] = printf("%s:%s:%s\n", local, shared, label.text);
}
extern "C" __global__ void silent(int *out) {
    out[blockIdx.x] = blockIdx.x;
}
"""


def run(cli, cubin, mode, kernel, params, *, grid=1, block=1, memory=None, fault=None):
    args = [cli, "run", "--summary", "--workers=4", f"--{mode}", f"--param-hex={params.hex()}"]
    if mode == "mechanism":
        args.append("--hazards=trap")
    if memory is not None:
        args.append(f"--global={memory.hex()}")
    proc = subprocess.run([*args, cubin, kernel, str(grid), str(block)],
                          capture_output=True, text=True, encoding="utf8", timeout=30)
    if not proc.stdout:
        raise RuntimeError(proc.stderr)
    report = json.loads(proc.stdout)
    if fault:
        error = report["fault"]
        assert proc.returncode == 1 and error["mnemonic"] == "CALL", report
        assert fault in error["message"], error
    else:
        assert proc.returncode == 0 and "fault" not in report, report
    return report


def check(cli, cubin, mode):
    def issue(kernel, params, **options):
        return run(cli, cubin, mode, kernel, params, **options)

    for kernel in ("check", "log_if"):
        r = issue(kernel, struct.pack("<I", 4), block=4)
        assert "device_stdout" not in r and "device_stdout_truncated" not in r
    fault = issue("check", struct.pack("<I", 2), block=4,
                  fault="device assertion failed (i < n)")["fault"]
    assert "check.cu:5" in fault["message"] and "check(int)" in fault["message"], fault
    assert fault["active_mask"] == 0xc, fault
    r = issue("log_if", struct.pack("<I", 2), block=4)
    assert r["device_stdout"] == "x2\n" and not r["device_stdout_truncated"], r

    memory = bytearray(b"\xcc" * 256)
    memory[64:68] = b"abc\0"

    def verify(r, text, returned, *, truncated=False):
        assert r.get("device_stdout", "") == text, repr(r.get("device_stdout", "")[:400])
        assert r.get("device_stdout_truncated", False) == truncated
        expected = bytearray(memory)
        struct.pack_into(f"<{len(returned)}i", expected, 0, *returned)
        assert bytes.fromhex(r["global"]) == expected, r["global"]

    r = issue("greeting", struct.pack("<Q", 0), memory=memory)
    verify(r, "hello!\n", [0])
    r = issue("line", struct.pack("<QifQ", 0, -42, 1.25, 64), grid=2, block=3, memory=memory)
    assert r["workers"] == 1, r
    # CTA scheduling may differ in mechanism mode. Preserve lane order within a call.
    lines = [f"{cta}.{i} -0042 1.250 0x123456789abcdef 0x40 abc %\n"
             for cta in range(2) for i in range(3)]
    if r["device_stdout"].startswith("1."):
        lines = lines[3:] + lines[:3]
    verify(r, "".join(lines), [7] * 6)
    r = issue("characters", struct.pack("<Q", 0), memory=memory)
    verify(r, '[\0\ufffd"]   ab 0x9      017 +1.25e+00 3.000 0x1.8p+0\n', [9])
    r = issue("windows", struct.pack("<Q8s", 0, b"grid"), memory=memory)
    verify(r, "local:ab:grid\n", [3])
    r = issue("silent", struct.pack("<Q", 0), grid=2, memory=memory)
    verify(r, "", [0, 1])
    assert r["workers"] == (1 if mode == "mechanism" else 2), r

    def dynamic(fmt, pointer=64, *, fault=None):
        address = 0 if fmt is None else 128
        if fmt is not None:
            memory[128:129 + len(fmt)] = fmt + b"\0"
        return issue("dynamic_string", struct.pack("<QQQ", 0, address, pointer),
                     memory=memory, fault=fault)

    verify(dynamic(None), "", [-1])
    verify(dynamic("中文😀[%s]\n".encode()), "中文😀[abc]\n", [1])
    verify(dynamic(b"%s", 0), "(null)", [1])
    memory[-3:] = b"XYZ"
    verify(dynamic(b"%.3s", 253), "XYZ", [1])
    for invalid in (253, 0x03000001, 0x100fffffc, (1 << 64) - 1):
        r = dynamic(b"%s", invalid, fault="vprintf")
        assert r["fault"]["active_mask"] == 1 and "device_stdout" not in r
    for fmt in (b"before%n", b"%2$s", b"trailing%"):
        r = dynamic(fmt, fault="vprintf")
        assert "device_stdout" not in r  # invalid calls cannot publish a partial line
    r = issue("dynamic_width", struct.pack("<Qi", 0, -8), memory=memory)
    verify(r, "-17     ", [2])
    if mode == "precise":
        r = issue("dynamic_width", struct.pack("<Qi", 0, -(1 << 31)), memory=memory)
        verify(r, "-17" + " " * ((1 << 20) - 3), [2], truncated=True)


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
                check(args.cli, cubin, mode)
            print(f"sm{arch} assertion details, active masks and bounded device printf matched")


if __name__ == "__main__":
    main()
