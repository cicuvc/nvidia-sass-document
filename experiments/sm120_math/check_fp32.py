#!/usr/bin/env python3
"""Compare sm_120 FP32 division and square root against host FP32 operations.

Run at the repository root with an sm_120 GPU and a C compiler. The default
test covers 50,331,648 inputs per operation. Use --all-sqrt to check the
square root of every FP32 input bit pattern. A batch owns 24 MiB on device.
"""
import argparse
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/sassllvm")]
from assembler import CudaModule
from sassllvm import compile_ir
from test_refine import kernel

SAMPLES = 1 << 21
CASES = ("random bit patterns", "[1, 2)", "positive subnormals and zero",
         "[2, 4)", "smallest normal exponent")


def reference(directory):
    library = Path(directory) / "reference.so"
    subprocess.run([os.environ.get("CC", "cc"), "-O3", "-ffp-contract=off",
                    "-fno-math-errno", "-shared", "-fPIC", HERE / "reference.c",
                    "-o", library, "-lm"], check=True)
    lib = ctypes.CDLL(str(library))
    lib.fill.restype = None
    lib.fill.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                         ctypes.c_int, ctypes.c_uint]
    lib.diff.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_int, ctypes.c_int]
    lib.diff.restype = ctypes.c_int
    return lib


def check(lib, schedule, op, *, exhaustive=False):
    image = compile_ir(kernel("float", op, grid=True), schedule_mode=schedule)
    module = CudaModule(image.cubin)
    nbytes = SAMPLES * 4
    xs = ctypes.create_string_buffer(nbytes)
    ys = ctypes.create_string_buffer(nbytes)
    buffers = []
    failures = 0
    try:
        for _ in range(3):
            buffers.append(module.devmem_alloc(nbytes))
        if exhaustive:
            assert op == "sqrt"
            cases = [(5, f"bits {n:x}0000000..{n:x}fffffff", n << 28, (1 << 28)//SAMPLES)
                     for n in range(16)]
        else:
            cases = [(mode, name, 0, 8 if mode == 0 else 4) for mode, name in enumerate(CASES)]
        for mode, name, start, batches in cases:
            misses = 0
            for batch in range(batches):
                lib.fill(xs, ys, SAMPLES, mode, start + batch * SAMPLES)
                module.device_write(buffers[1], xs.raw)
                if op == "fdiv":
                    module.device_write(buffers[2], ys.raw)
                module.launch(image.allocation.kernel.name, grid=(SAMPLES//256,),
                              block=(256,), args=buffers)
                module.synchronize()
                got = bytes(module.device_read(buffers[0], nbytes))
                misses += lib.diff(xs, ys, got, SAMPLES, int(op == "sqrt"))
            failures += misses
            print(f"{op} {name}   {misses} mismatches in {batches*SAMPLES:,}", flush=True)
    finally:
        for buf in buffers:
            module.devmem_free(buf)
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", choices=("default", "tuned"), default="tuned")
    parser.add_argument("--all-sqrt", action="store_true",
                        help="test sqrt only, sweeping all 2^32 input bit patterns")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        lib = reference(directory)
        if args.all_sqrt:
            return int(check(lib, args.schedule, "sqrt", exhaustive=True) != 0)
        return int(sum(check(lib, args.schedule, op) for op in ("fdiv", "sqrt")) != 0)


if __name__ == "__main__":
    sys.exit(main())
