"""Reschedule cuBLAS 13.7's nvjet FP16 HGEMM on sm_120.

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


BZ = 'nvjet_sm120_hhh_mma_16x32x128_8_16x8x128_tmaAB_alignCD4_bz_NNNN'
BX = 'nvjet_sm120_hhh_mma_16x32x128_8_16x8x128_tmaAB_alignCD4_bx_NNNN'
MANUAL_MNEMONICS = {
    'SYNCS', 'UTMALDG', 'FENCE', 'ELECT', 'MEMBAR', 'NANOSLEEP', 'UTMACCTL',
}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--cubin', '--bz-cubin', dest='bz_cubin', type=Path,
                      help='use this extracted beta=0 module instead of CUPTI')
    args.add_argument('--bx-cubin', type=Path,
                      help='use this extracted beta!=0 module instead of CUPTI')
    args.add_argument('--latency-profile', type=Path)
    options = args.parse_args()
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
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            variants = [
                ('beta=0', BZ, options.bz_cubin or tmp / 'hgemm-bz.cubin',
                 (1, 0), ((1, 0, False), (0.75, 0, False)),
                 ((64, 64, 64), (64, 64, 128), (128, 64, 64),
                  (128, 65, 64), (32, 32, 32))),
                ('beta!=0', BX, options.bx_cubin or tmp / 'hgemm-bx.cubin',
                 (-1, 1), ((-1, 1, False), (0.75, -0.5, True)),
                 ((64, 64, 64),)),
            ]
            total_cases = total_outputs = 0
            for name, symbol, path, capture_args, scalar_cases, shapes in variants:
                versions = [('cuBLAS', None)]
                if not path.exists():
                    with capture_module(cuda, path, symbol):
                        run_case(blas, handle, stream, versions, 64, 64, 64,
                                 capture_args[0], capture_args[1], False, 43,
                                 hgemm=True, expected_symbol=symbol)

                raw, = [f for f in dump_cubin(str(path)) if f.name == symbol]
                hmma = sum('HMMA.16816.F16 ' in inst.text for inst in raw.insts)
                ldsm = sum('LDSM.' in inst.text for inst in raw.insts)
                tma = sum('UTMALDG.3D ' in inst.text for inst in raw.insts)
                assert hmma and ldsm and tma
                print(f'{name}: {len(raw.insts)} instructions including '
                      f'{hmma} HMMA.16816.F16, {ldsm} LDSM and {tma} UTMALDG.3D',
                      flush=True)
                new, explicit = rebuild(path, raw, options.latency_profile,
                                        preserve_mnemonics=MANUAL_MNEMONICS)
                versions.extend((label, load_function(stack, image, symbol))
                                for label, image in [('extracted', path.read_bytes()),
                                                     ('rescheduled', new)])

                marked, stores = re.subn(
                    r'((?:@!?\w+\s+)?STG\.E\.64 [^;\n]+, )\{[^}\n]+\};',
                    r'\1{RZ,RZ};', explicit)
                native_stores = sum('STG.E.64 ' in inst.text for inst in raw.insts)
                assert stores and stores == native_stores
                witness = replace_words(new, load_kernel(str(path), symbol),
                                        assemble_flat(marked))
                zero = load_function(stack, witness, symbol)

                cases = outputs = 0
                for m, n, k in shapes:
                    for alpha, beta, device in scalar_cases:
                        runs = versions if cases else versions + [('zero-store witness', zero)]
                        outputs += run_case(blas, handle, stream, runs, m, n, k,
                                            alpha, beta, device, 1901 + total_cases,
                                            hgemm=True, expected_symbol=symbol)
                        cases += 1
                        total_cases += 1
                    print(f'{name} {m}x{n}x{k}: FP16 bit-exact', flush=True)
                total_outputs += outputs
                print(f'{name}: {cases} cases, {outputs} FP16 outputs per version',
                      flush=True)
            print(f'PASS: {total_cases} cases, {total_outputs} FP16 outputs per version')


if __name__ == '__main__':
    main()
