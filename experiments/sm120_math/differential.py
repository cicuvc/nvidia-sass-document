"""Compare device bit patterns against a host scalar reference in fixed-size batches."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/sassllvm")]
from assembler import CudaModule
from sassllvm import compile_ir
from test_refine import kernel


def reference(directory, source):
    library = Path(directory) / "reference.so"
    subprocess.run([os.environ.get("CC", "cc"), "-O3", "-ffp-contract=off",
                    "-fno-math-errno", "-shared", "-fPIC", HERE / source,
                    "-o", library, "-lm"], check=True)
    lib = ctypes.CDLL(str(library))
    lib.fill.restype = None
    lib.fill.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                         ctypes.c_int, ctypes.c_uint]
    lib.diff.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_int, ctypes.c_int]
    lib.diff.restype = ctypes.c_int
    return lib


def check(lib, schedule, op, kind, samples, cases):
    image = compile_ir(kernel(kind, op, grid=True), schedule_mode=schedule)
    module = CudaModule(image.cubin)
    nbytes = samples * (4 if kind == "float" else 8)
    xs = ctypes.create_string_buffer(nbytes)
    ys = ctypes.create_string_buffer(nbytes)
    buffers = []
    failures = 0
    try:
        for _ in range(3):
            buffers.append(module.devmem_alloc(nbytes))
        for mode, name, start, batches in cases:
            misses = 0
            for batch in range(batches):
                lib.fill(xs, ys, samples, mode, start + batch * samples)
                module.device_write(buffers[1], xs.raw)
                if op == "fdiv":
                    module.device_write(buffers[2], ys.raw)
                module.launch(image.allocation.kernel.name, grid=(samples//256,),
                              block=(256,), args=buffers)
                module.synchronize()
                got = bytes(module.device_read(buffers[0], nbytes))
                misses += lib.diff(xs, ys, got, samples, int(op == "sqrt"))
            failures += misses
            print(f"{kind} {op} {name}   {misses} mismatches in {batches*samples:,}", flush=True)
    finally:
        for buf in buffers:
            module.devmem_free(buf)
    return failures
