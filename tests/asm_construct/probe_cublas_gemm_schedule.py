"""Reschedule and execute cuBLAS 13.7's small-N FP32 GEMM on sm_120.

CUDA_ROOT=/usr/local/cuda-13.4 python3 tests/asm_construct/probe_cublas_gemm_schedule.py
"""
import argparse
import ctypes as C
import os
import random
import re
import struct
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

from test_reschedule_cubin import rebuild, replace_words
from assembler import assemble_flat
from assembler.runner import _check, _cuda
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin


SYMBOL = ('_Z16gemmSN_NN_kernelIfLi128ELi2ELi4ELi8ELi4ELi4ELb0E'
          '30cublasGemvTensorStridedBatchedIKfES2_S0_IfEEv22cublasGemmSmallNParamsIT7_T8_T9_T_E')
LIBRARY = 'libcublasLt.so.13.7.0.27'
ELF = 'libcublasLt.so.13.7.0.44.sm_120.cubin'
PTR = C.c_void_p


class KernelNode(C.Structure):
    # CUDA_KERNEL_NODE_PARAMS_v2, from cuda.h.
    _fields_ = [('func', PTR), ('grid', C.c_uint * 3), ('block', C.c_uint * 3),
                ('shared', C.c_uint), ('params', PTR), ('extra', PTR),
                ('kern', PTR), ('ctx', PTR)]


def cublas(status):
    if status:
        raise RuntimeError(f'cuBLAS status {status}')


def floats(values):
    return struct.pack(f'<{len(values)}f', *values)


def halves(values):
    return struct.pack(f'<{len(values)}e', *values)


def allocate(stack, nbytes):
    ptr = PTR()
    _check(_cuda().cuMemAlloc_v2(C.byref(ptr), C.c_size_t(nbytes)))
    stack.callback(_cuda().cuMemFree_v2, ptr)
    return ptr


def write(ptr, data):
    _check(_cuda().cuMemcpyHtoD_v2(PTR(ptr), data, C.c_size_t(len(data))))


def read(ptr, nbytes):
    out = C.create_string_buffer(nbytes)
    _check(_cuda().cuMemcpyDtoH_v2(out, PTR(ptr), C.c_size_t(nbytes)))
    return out.raw


def load_function(stack, image, symbol=SYMBOL):
    module, func = PTR(), PTR()
    _check(_cuda().cuModuleLoadData(C.byref(module), image))
    stack.callback(_cuda().cuModuleUnload, module)
    _check(_cuda().cuModuleGetFunction(C.byref(func), module, symbol.encode()))
    return func


def run_case(blas, handle, stream, functions, m, n, k, alpha, beta, device_scalars, seed,
             *, bf16_symbol=None, hgemm=False, tf32=False, expected_symbol=None, batch=1):
    assert sum(map(bool, (bf16_symbol, hgemm, tf32))) <= 1
    lib = _cuda()
    rng = random.Random(seed)
    # Dyadic inputs keep every product and partial sum exactly representable in FP32.
    if hgemm:
        # Integer dot products and the chosen half scalars are exact in FP16.
        a, b, c = [[rng.randrange(-4, 5) for _ in range(batch*size)]
                   for size in (m*k, k*n, m*n)]
    else:
        a, b, c = [[rng.randrange(-32, 33) / 8 for _ in range(batch*size)]
                   for size in (m*k, k*n, m*n)]
    if bf16_symbol:
        # Exercise BF16 exponents outside the FP16 range; the opposite
        # scaling of B keeps the FP32 dot products exactly representable.
        a = [v * 2**18 for v in a]
        b = [v * 2**-18 for v in b]
    ref = [alpha * sum(a[t*m*k + row + i*m] * b[t*k*n + i + col*k] for i in range(k))
           + beta*c[t*m*n + row + col*m] for t in range(batch) for col in range(n) for row in range(m)]
    inputs = [floats(a), floats(b)]
    if bf16_symbol:
        # Each chosen input has 16 zero low bits in its FP32 encoding.
        assert all(not any(raw[j::4]) for raw in inputs for j in (0, 1))
        inputs = [b''.join(word[2:] for word, in struct.iter_unpack('4s', raw)) for raw in inputs]
    elif hgemm:
        inputs = [halves(a), halves(b)]
    output_data = halves(c) if hgemm else floats(c)
    expected_output = halves(ref) if hgemm else floats(ref)
    guard = bytes.fromhex('1734c9fe') * 16
    with ExitStack() as stack:
        ptrs = []
        for raw in [*inputs, output_data]:
            data = guard + raw + guard
            ptr = allocate(stack, len(data))
            write(ptr.value, data)
            ptrs.append(PTR(ptr.value + len(guard)))
        cublas(blas.cublasSetPointerMode_v2(handle, int(device_scalars)))
        scalar_args = []
        host_scalars = []
        for value in (alpha, beta):
            if device_scalars:
                ptr = allocate(stack, 2 if hgemm else 4)
                write(ptr.value, halves([value]) if hgemm else floats([value]))
                scalar_args.append(ptr)
            elif hgemm:
                scalar = C.c_uint16(struct.unpack('<H', halves([value]))[0])
                host_scalars.append(scalar)
                scalar_args.append(C.pointer(scalar))
            else:
                scalar = C.c_float(value)
                host_scalars.append(scalar)
                scalar_args.append(C.pointer(scalar))
        _check(lib.cuStreamBeginCapture_v2(stream, 1))  # thread-local
        # Column-major NN. Capture preserves the opaque
        # kernel parameter struct (including device pointers and epilogue flags).
        if hgemm:
            cublas(blas.cublasHgemmStridedBatched(
                handle, 0, 0, m, n, k, scalar_args[0],
                ptrs[0], m, C.c_longlong(m*k), ptrs[1], k, C.c_longlong(k*n),
                scalar_args[1], ptrs[2], m, C.c_longlong(m*n), batch))
        elif bf16_symbol:
            # CUDA_R_16BF=14, CUDA_R_32F=0, CUBLAS_COMPUTE_32F=68, DEFAULT=-1
            cublas(blas.cublasGemmStridedBatchedEx(
                handle, 0, 0, m, n, k, scalar_args[0],
                ptrs[0], 14, m, C.c_longlong(m*k), ptrs[1], 14, k, C.c_longlong(k*n),
                scalar_args[1], ptrs[2], 0, m, C.c_longlong(m*n), batch, 68, -1))
        elif tf32:
            # CUDA_R_32F=0, CUBLAS_COMPUTE_32F_FAST_TF32=77, DEFAULT=-1
            cublas(blas.cublasGemmStridedBatchedEx(
                handle, 0, 0, m, n, k, scalar_args[0],
                ptrs[0], 0, m, C.c_longlong(m*k), ptrs[1], 0, k, C.c_longlong(k*n),
                scalar_args[1], ptrs[2], 0, m, C.c_longlong(m*n), batch, 77, -1))
        else:
            cublas(blas.cublasSgemmStridedBatched(
                handle, 0, 0, m, n, k, scalar_args[0],
                ptrs[0], m, C.c_longlong(m*k), ptrs[1], k, C.c_longlong(k*n),
                scalar_args[1], ptrs[2], m, C.c_longlong(m*n), batch))
        graph = PTR()
        _check(lib.cuStreamEndCapture(stream, C.byref(graph)))
        stack.callback(lib.cuGraphDestroy, graph)
        count = C.c_size_t()
        _check(lib.cuGraphGetNodes(graph, None, C.byref(count)))
        assert count.value == 1, f'expected one GEMM launch, got {count.value} nodes'
        node = PTR()
        _check(lib.cuGraphGetNodes(graph, C.byref(node), C.byref(count)))
        params = KernelNode()
        _check(lib.cuGraphKernelNodeGetParams_v2(node, C.byref(params)))
        name = C.c_char_p()
        if params.func:
            _check(lib.cuFuncGetName(C.byref(name), PTR(params.func)))
        else:
            _check(lib.cuKernelGetName(C.byref(name), PTR(params.kern)))
        if name.value.decode() != (expected_symbol or bf16_symbol or SYMBOL):
            raise AssertionError(f'{m}x{n}x{k}: dispatched {name.value.decode()}')

        executable = PTR()
        _check(lib.cuGraphInstantiateWithFlags(C.byref(executable), graph, C.c_ulonglong(0)))
        stack.callback(lib.cuGraphExecDestroy, executable)
        for label, func in functions:
            expected = guard + (bytes(len(expected_output)) if label == 'zero-store witness'
                                else expected_output) + guard
            write(ptrs[2].value - len(guard), guard + output_data + guard)
            # Pageable HtoD can return after staging. The capture stream is
            # nonblocking, so order the default-stream uploads before replay.
            _check(lib.cuStreamSynchronize(None))
            if func:
                params.func = func.value
                params.kern = params.ctx = None
                _check(lib.cuGraphExecKernelNodeSetParams_v2(
                    executable, node, C.byref(params)))
            _check(lib.cuGraphLaunch(executable, stream))
            try:
                _check(lib.cuStreamSynchronize(stream))
            except RuntimeError as exc:
                raise RuntimeError(f'{label} {m}x{n}x{k}, alpha={alpha}, beta={beta}') from exc
            observed = read(ptrs[2].value - len(guard), len(expected))
            if observed != expected:
                width = 2 if hgemm else 4
                i = next(i for i in range(0, len(observed), width)
                         if observed[i:i+width] != expected[i:i+width])
                raise AssertionError(f'{label} {m}x{n}x{k} alpha={alpha} beta={beta} '
                                     f'device={device_scalars} output word {(i-len(guard))//width}: '
                                     f'got {observed[i:i+width].hex()}, '
                                     f'expected {expected[i:i+width].hex()}')
            for p, raw in zip(ptrs[:2], inputs):
                wanted = guard + raw + guard
                assert read(p.value - len(guard), len(wanted)) == wanted
    return len(ref)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--latency-profile", type=Path)
    options = args.parse_args()
    cuda = Path(os.environ.get('CUDA_ROOT', '/usr/local/cuda-13.4')).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ELF
        subprocess.run([cuda/'bin/cuobjdump', '-arch', 'sm_120', '-xelf', ELF,
                        cuda/'lib64'/LIBRARY], cwd=tmp, check=True)
        raw, = [f for f in dump_cubin(str(path)) if f.name == SYMBOL]
        image, explicit = rebuild(path, raw, options.latency_profile)
        # A fourth image makes the graph update observable independently of
        # numerical equivalence: all four scalar output stores write zero.
        marked, stores = re.subn(r'(STG\.E [^;\n]+, )R\d+;', r'\1RZ;', explicit)
        assert stores == 4
        witness_image = replace_words(image, load_kernel(str(path), SYMBOL), assemble_flat(marked))
        original_image = path.read_bytes()

    # Load the Lt dependency from the same toolkit as the selected cubin.
    C.CDLL(str(cuda/'lib64'/LIBRARY), mode=C.RTLD_GLOBAL)
    blas = C.CDLL(str(cuda/'lib64/libcublas.so.13.7.0.27'))
    with ExitStack() as stack:
        handle = PTR()
        cublas(blas.cublasCreate_v2(C.byref(handle)))
        stack.callback(blas.cublasDestroy_v2, handle)
        original = load_function(stack, original_image)
        rebuilt = load_function(stack, image)
        witness = load_function(stack, witness_image)
        functions = [('cuBLAS', None), ('extracted', original), ('rescheduled', rebuilt)]
        stream = PTR()
        _check(_cuda().cuStreamCreate(C.byref(stream), 1))
        stack.callback(_cuda().cuStreamDestroy_v2, stream)
        cublas(blas.cublasSetStream_v2(handle, stream))
        workspace = allocate(stack, 4 << 20)
        cublas(blas.cublasSetWorkspace_v2(handle, workspace, C.c_size_t(4 << 20)))
        outputs = cases = 0
        for m, n, k in ((4, 4, 4), (8, 8, 8), (16, 16, 16), (15, 4, 7),
                        (125, 4, 31), (513, 4, 32), (8193, 4, 32)):
            for alpha, beta, device in ((1, 0, False), (-1, 1, False), (0.75, -0.5, True)):
                versions = functions if cases else functions + [('zero-store witness', witness)]
                outputs += run_case(blas, handle, stream, versions, m, n, k,
                                    alpha, beta, device, 700 + cases)
                cases += 1
            print(f'{m}x{n}x{k}: cuBLAS, extracted and rescheduled outputs bit-exact', flush=True)
        print(f'PASS: {cases} cases, {outputs} FP32 outputs per version')


if __name__ == '__main__':
    main()
