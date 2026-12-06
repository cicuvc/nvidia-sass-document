"""Reschedule cuBLAS 13.7's CUTLASS TF32 GEMM on sm_120.

Run directly or pass --cubin PATH to replay a previously captured native module.
"""
import argparse
import ctypes as C
import os
import re
import tempfile
from contextlib import ExitStack
from pathlib import Path

from probe_cublas_bf16_schedule import capture_module
from probe_cublas_gemm_schedule import (LIBRARY, PTR, allocate, cublas, load_function,
                                        run_case)
from test_reschedule_cubin import rebuild, replace_words
from assembler import assemble_flat
from assembler.runner import _check, _cuda
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin


SYMBOL = ('_ZN7cutlass7Kernel2I50cutlass_80_tensorop_s1688gemm_'
          '64x64_16x6_nn_align4EEvNT_6ParamsE')


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--cubin', type=Path,
                      help='use this extracted module instead of subscribing to CUPTI')
    args.add_argument('--latency-profile', type=Path)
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
            path = Path(stack.enter_context(tempfile.TemporaryDirectory())) / 'tf32.cubin'
            with capture_module(cuda, path, SYMBOL):
                run_case(blas, handle, stream, versions, 256, 256, 256, 1, 0, False, 37,
                         tf32=True, expected_symbol=SYMBOL)

        raw, = [f for f in dump_cubin(str(path)) if f.name == SYMBOL]
        hmma = sum('HMMA.1688.F32.TF32 ' in inst.text for inst in raw.insts)
        ldsm = sum('LDSM.16.M88.4 ' in inst.text for inst in raw.insts)
        f2fp = sum('F2FP.TF32.F32.PACK_B ' in inst.text for inst in raw.insts)
        assert hmma and ldsm and f2fp
        print(f'{len(raw.insts)} instructions including {hmma} HMMA.1688.F32.TF32, '
              f'{ldsm} LDSM.16.M88.4 and {f2fp} F2FP.TF32.F32.PACK_B', flush=True)
        new, explicit = rebuild(path, raw, options.latency_profile)
        versions.extend((label, load_function(stack, image, SYMBOL))
                        for label, image in [('extracted', path.read_bytes()),
                                             ('rescheduled', new)])

        # Force every 128-bit matrix store to zero. Keep the separate STRONG
        # store (if this kernel has one) untouched.
        marked, stores = re.subn(
            r'((?:@!?\w+\s+)?STG\.E\.128 [^;\n]+, )\{[^}\n]+\};',
            r'\1{RZ,RZ,RZ,RZ};', explicit)
        native_stores = sum('STG.E.128 ' in inst.text for inst in raw.insts)
        assert stores and stores == native_stores
        witness = replace_words(new, load_kernel(str(path), SYMBOL), assemble_flat(marked))
        zero = load_function(stack, witness, SYMBOL)

        outputs = cases = 0
        for m, n, k in ((64, 64, 16), (68, 67, 36), (128, 65, 32), (256, 256, 128)):
            for alpha, beta, device in ((1, 0, False), (-1, 1, False), (0.75, -0.5, True)):
                runs = versions if cases else versions + [('zero-store witness', zero)]
                outputs += run_case(blas, handle, stream, runs, m, n, k, alpha, beta, device,
                                    1601 + cases, tf32=True, expected_symbol=SYMBOL)
                cases += 1
            print(f'{m}x{n}x{k}: bit-exact', flush=True)
        print(f'PASS: {cases} cases, {outputs} FP32 outputs per version')


if __name__ == '__main__':
    main()
