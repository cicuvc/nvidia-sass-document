"""Reschedule cuBLAS 13.7's batched BF16 Tensor Core GEMM on sm_120.

Run directly or pass --cubin PATH to replay a previously captured native module.
"""
import argparse
import ctypes as C
import os
import re
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

from probe_cublas_gemm_schedule import (LIBRARY, PTR, allocate, cublas, load_function,
                                        run_case)
from test_reschedule_cubin import rebuild, replace_words
from assembler import assemble_flat
from assembler.runner import _check, _cuda
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin

SYMBOL = ('_ZN7cutlass7Kernel2I62cutlass_75_wmma_tensorop_s161616gemm_bf16_'
          '32x32_32x1_nn_align1EEvNT_6ParamsE')


@contextmanager
def capture_module(cuda, path, symbol=SYMBOL):
    # CUpti_ResourceData and CUpti_ModuleResourceData (cupti_callbacks.h).
    class Module(C.Structure):
        _fields_ = [('id', C.c_uint32), ('size', C.c_size_t), ('cubin', PTR)]

    class Resource(C.Structure):
        _fields_ = [('context', PTR), ('handle', PTR), ('descriptor', C.POINTER(Module))]

    cupti = C.CDLL(str(cuda / 'extras/CUPTI/lib64/libcupti.so'))
    images = set()
    section = b'.text.' + symbol.encode() + b'\0'

    @C.CFUNCTYPE(None, PTR, C.c_int, C.c_uint32, C.POINTER(Resource))
    def loaded(_, domain, event, resource):
        mod = resource.contents.descriptor.contents
        image = C.string_at(mod.cubin, mod.size)
        if section in image:
            images.add(image)

    sub = PTR()
    def check(status):
        if status:
            raise RuntimeError(f'CUPTI status {status}')

    check(cupti.cuptiSubscribe(C.byref(sub), loaded, None))
    try:
        check(cupti.cuptiEnableCallback(1, sub, 3, 6))  # RESOURCE / MODULE_LOADED
        yield
    finally:
        check(cupti.cuptiUnsubscribe(sub))
    if len(images) != 1:
        raise RuntimeError(f'expected one loaded ELF defining {symbol}, found {len(images)}')
    path.write_bytes(images.pop())


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--cubin', type=Path, help='use this extracted module instead of subscribing to CUPTI')
    args.add_argument("--latency-profile", type=Path)
    options = args.parse_args()
    path = options.cubin
    cuda = Path(os.environ.get('CUDA_ROOT', '/usr/local/cuda-13.4')).resolve()
    C.CDLL(str(cuda / 'lib64' / LIBRARY), mode=C.RTLD_GLOBAL)
    blas = C.CDLL(str(cuda / 'lib64/libcublas.so.13.7.0.27'))
    with ExitStack() as stack:
        handle, stream = PTR(), PTR()
        cublas(blas.cublasCreate_v2(C.byref(handle)))
        stack.callback(blas.cublasDestroy_v2, handle)
        _check(_cuda().cuStreamCreate(C.byref(stream), 1))
        stack.callback(_cuda().cuStreamDestroy_v2, stream)
        cublas(blas.cublasSetStream_v2(handle, stream))
        workspace = allocate(stack, 4 << 20)
        cublas(blas.cublasSetWorkspace_v2(handle, workspace, C.c_size_t(4 << 20)))
        versions = [('cuBLAS', None)]
        if path is None:
            path = Path(stack.enter_context(tempfile.TemporaryDirectory())) / 'gemm.cubin'
            with capture_module(cuda, path):
                run_case(blas, handle, stream, versions, 11, 11, 11, 1, 0, False, 19,
                         batch=17, bf16_symbol=SYMBOL)

        raw, = [f for f in dump_cubin(str(path)) if f.name == SYMBOL]
        hmma = sum('HMMA.16816.F32.BF16 ' in inst.text for inst in raw.insts)
        assert hmma > 0
        print(f'{len(raw.insts)} instructions including {hmma} static HMMA.16816.F32.BF16', flush=True)
        new, explicit = rebuild(path, raw, options.latency_profile)
        versions.extend((label, load_function(stack, image, SYMBOL))
                        for label, image in [('extracted', path.read_bytes()), ('rescheduled', new)])
        # Keep the STRONG store to the split-K semaphore intact. Only the
        # plain 32-bit stores to matrix C write zero in this separate image.
        marked, stores = re.subn(r'(\bSTG\.E [^;\n]+, )R\d+;', r'\1RZ;', explicit)
        assert stores > 0 and stores == sum('STG.E ' in inst.text for inst in raw.insts)
        witness = replace_words(new, load_kernel(str(path), SYMBOL), assemble_flat(marked))
        zero = load_function(stack, witness, SYMBOL)

        outputs = cases = 0
        for m, n, k in ((11, 11, 11), (19, 11, 29), (31, 11, 33)):
            for alpha, beta, device in ((1, 0, False), (-1, 1, False), (0.75, -0.5, True)):
                runs = versions if cases else versions + [('zero-store witness', zero)]
                outputs += run_case(blas, handle, stream, runs, m, n, k, alpha, beta, device,
                                    1229 + cases, batch=17, bf16_symbol=SYMBOL)
                cases += 1
            print(f'{m}x{n}x{k}, batch 17: bit-exact', flush=True)
        print(f'PASS: {cases} cases, {outputs} FP32 outputs per version')


if __name__ == '__main__':
    main()
