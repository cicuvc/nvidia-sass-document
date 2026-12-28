"""Paired CUDA Graph timings, full output checks and optional cuBLAS baseline."""
from contextlib import ExitStack, contextmanager
import ctypes as C
from functools import partial
from hashlib import sha256
from importlib import import_module
from math import isqrt
import os
from pathlib import Path
from statistics import median

import numpy as np

from assembler.runner import _check, _cuda
from .timing import paired_timings

gemm = import_module("llvm-sass.examples.bf16_gemm_4warp")
P = C.c_void_p
GUARD = 128  # BF16 words on either side of every allocation
R_16BF, COMPUTE_32F = 14, 68
SIZES = [(4096, 4096, 32), (256, 384, 224), (1024, 1024, 1024),
         (2048, 2048, 2048), (4096, 4096, 4096)]


def bf16(x):
    """Finite, normal inputs or exact zeros. Round ties to even."""
    u = x.view(np.uint32)
    return ((u + 0x7fff + ((u >> 16) & 1)) >> 16).astype(np.uint16)


def problem(m, n, k):
    # Every FP32 partial sum is exact, regardless of the reduction tree.
    bound = min(32, isqrt((1 << 24) // k))
    if not bound:
        raise ValueError("K exceeds range for exact benchmark data")
    rng = np.random.default_rng(567 + m + n + k)

    def matrix(shape):
        v = rng.integers(-bound, bound + 1, shape, dtype=np.int16)
        return v.astype(np.float32) * np.float32(1 / 8)

    a, b = matrix((m, k)), matrix((k, n))
    return bf16(a), bf16(b), bf16(a @ b)


@contextmanager
def primary():
    """Load the direct images and cuBLAS in the same CUDA primary context."""
    api = _cuda()
    _check(api.cuInit(0))
    ctx = P()
    _check(api.cuDevicePrimaryCtxRetain(C.byref(ctx), 0))
    try:
        _check(api.cuCtxPushCurrent_v2(ctx))
        try:
            yield api
        finally:
            _check(api.cuCtxPopCurrent_v2(C.byref(ctx)))
    finally:
        _check(api.cuDevicePrimaryCtxRelease_v2(0))


def device(api):
    name = C.create_string_buffer(128)
    _check(api.cuDeviceGetName(name, len(name), 0))
    version = C.c_int()
    _check(api.cuDriverGetVersion(C.byref(version)))
    info = dict(name=name.value.decode(), cuda_driver_api=version.value, numpy=np.__version__)
    for key, attr in (("sms", 16), ("major", 75), ("minor", 76)):
        _check(api.cuDeviceGetAttribute(C.byref(version), attr, 0))
        info[key] = version.value
    if (info["major"], info["minor"]) != (12, 0):
        raise RuntimeError("select an sm_120 GPU with CUDA_VISIBLE_DEVICES")
    return info


def load(api, stack, cubin):
    mod, fn = P(), P()
    _check(api.cuModuleLoadData(C.byref(mod), cubin))
    stack.callback(api.cuModuleUnload, mod)
    _check(api.cuModuleGetFunction(C.byref(fn), mod, f"_Z{len(gemm.NAME)}{gemm.NAME}".encode()))
    value = C.c_int()
    stats = {}
    for key, attr in (("shared_bytes", 1), ("local_bytes", 3), ("registers", 4)):
        _check(api.cuFuncGetAttribute(C.byref(value), attr, fn))
        stats[key] = value.value
    _check(api.cuOccupancyMaxActiveBlocksPerMultiprocessor(C.byref(value), fn, 128, C.c_size_t(0)))
    stats["max_blocks_per_sm"] = value.value

    def launch(c, a, b, m, n, k, stream):
        args = [c, a, b, C.c_uint(n), C.c_uint(k)]
        params = (P * len(args))(*(C.addressof(x) for x in args))
        _check(api.cuLaunchKernel(fn, *gemm.grid(m, n, k), 1, 128, 1, 1, 0, P(stream), params, None))

    return launch, stats


def cublas(stack):
    def check(rc):
        if rc:
            raise RuntimeError(f"cuBLAS status {rc}")

    lib = Path(os.environ.get("CUDA_HOME", "/usr/local/cuda")) / "lib64"
    C.CDLL(str(lib / "libcublasLt.so"), mode=C.RTLD_GLOBAL)
    blas = C.CDLL(str(lib / "libcublas.so"))
    h, version = P(), C.c_int()
    one, zero = C.c_float(1), C.c_float(0)
    check(blas.cublasCreate_v2(C.byref(h)))
    stack.callback(blas.cublasDestroy_v2, h)
    check(blas.cublasGetVersion_v2(h, C.byref(version)))

    def launch(c, a, b, m, n, k, stream):
        check(blas.cublasSetStream_v2(h, P(stream)))
        # Column-major view of the row-major problem, C^T = B^T A^T.
        check(blas.cublasGemmEx(h, 0, 0, n, m, k, C.byref(one), b, R_16BF, n,
                               a, R_16BF, k, C.byref(zero), c, R_16BF, n, COMPUTE_32F, -1))

    return launch, version.value


def buffer(api, stack, label, reference, *, output=False):
    """Return an aligned pointer and a full check to run outside the timed region."""
    host = np.full(reference.size + 2 * GUARD, 0xa591, dtype=np.uint16)
    host[GUARD:-GUARD] = 0x7fc1 if output else reference.ravel()
    base, size = P(), C.c_size_t(host.nbytes)
    _check(api.cuMemAlloc_v2(C.byref(base), size))
    stack.callback(api.cuMemFree_v2, base)
    _check(api.cuMemcpyHtoD_v2(base, host.ctypes.data_as(P), size))

    def check():
        _check(api.cuMemcpyDtoH_v2(host.ctypes.data_as(P), base, size))
        if np.any(host[:GUARD] != 0xa591) or np.any(host[-GUARD:] != 0xa591):
            raise ValueError(f"{label} overwritten guard")
        actual = host[GUARD:-GUARD].reshape(reference.shape)
        bad = actual != reference
        if bad.any():
            idx = np.unravel_index(bad.argmax(), reference.shape)
            raise ValueError(f"{label} differs in {bad.sum()} words, first {idx} "
                             f"got {actual[idx]:04x}, expected {reference[idx]:04x}")

    return P(base.value + GUARD * 2), check


def case(api, kernels, shape, pairs, seeds):
    m, n, k = shape
    gemm.grid(m, n, k)
    left, right, ref = problem(m, n, k)
    hashes = {name: sha256(data).hexdigest() for name, data in zip("ABC", (left, right, ref))}
    batch = min(64, max(1, (4 * 4096**3) // (m * n * k)))
    samples = {name: [] for name in kernels}
    with ExitStack() as stack:
        a, check_a = buffer(api, stack, "A", left)
        b, check_b = buffer(api, stack, "B", right)
        launchers, checks = {}, []
        for name, launch in kernels.items():
            c, check_c = buffer(api, stack, name, ref, output=True)
            fn = partial(launch, c, a, b, m, n, k)
            fn(0)
            _check(api.cuCtxSynchronize())
            check_c()
            check_a()
            check_b()
            launchers[name] = fn
            checks.append(check_c)
        # Each version has its own C. Check all buffers again after each seed.
        for seed in seeds:
            result = paired_timings(launchers, pairs=pairs, batch=batch, seed=seed)
            for name, row in result.items():
                samples[name].extend(row["samples_us"])
            for check in [check_a, check_b, *checks]:
                check()
    print(f"\n{m} x {n} x {k}, {batch} launches per graph")
    rows = {}
    for name, times in samples.items():
        us = median(times)
        tflops = 2 * m * n * k / us / 1e6
        print(f"{name:24} {us:9.3f} us  {tflops:7.2f} TFLOP/s")
        rows[name] = dict(median_us=us, tflops=tflops, samples_us=times)
    return dict(mnk=shape, batch=batch, sha256=hashes, timings=rows)


def benchmark(cubins, sizes, pairs, seeds, with_cublas):
    with primary() as api, ExitStack() as stack:
        info = device(api)
        print(info)
        kernels, stats = {}, {}
        if with_cublas:
            kernels["cuBLAS"], info["cublas"] = cublas(stack)
        for name, cubin in cubins.items():
            kernels[name], stats[name] = load(api, stack, cubin)
        cases = [case(api, kernels, size, pairs, seeds) for size in sizes or SIZES]
    return dict(device=info, attributes=stats, pairs=pairs, seeds=seeds, cases=cases)
