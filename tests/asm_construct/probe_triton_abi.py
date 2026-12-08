"""Compile representative Triton kernels and dump their PTX/SASS ABI surface."""
import argparse
import json
from pathlib import Path
import re

import torch
import triton
import triton.language as tl
from triton.backends.nvidia.compiler import CUDABackend
from triton.runtime.jit import MockTensor
from triton.tools.tensor_descriptor import TensorDescriptor


@triton.jit
def add_kernel(x, y, out, n, BLOCK: tl.constexpr):
    offs = tl.arange(0, BLOCK)
    mask = offs < n
    a = tl.load(x + offs, mask=mask)
    b = tl.load(y + offs, mask=mask)
    tl.store(out + offs, a + b, mask=mask)


@triton.jit
def affine_reduce_kernel(x, out, n, scale, BLOCK: tl.constexpr):
    offs = tl.arange(0, BLOCK)
    values = tl.load(x + offs, mask=offs < n, other=0.0)
    total = tl.sum(values * scale, axis=0)
    tl.store(out, total)


@triton.jit
def scale_kernel(x, out, n, scale, BLOCK: tl.constexpr):
    offs = tl.arange(0, BLOCK)
    mask = offs < n
    values = tl.load(x + offs, mask=mask)
    tl.store(out + offs, values * scale, mask=mask)


@triton.jit
def ids_kernel(out):
    pid = tl.program_id(0)
    tid = tl.arange(0, 32)
    tl.store(out + pid * 32 + tid, pid * 32 + tid)


@triton.jit
def matmul_kernel(a_ptr, b_ptr, c_ptr,
                  M: tl.constexpr, N: tl.constexpr, K: tl.constexpr,
                  BLOCK_M: tl.constexpr, BLOCK_N: tl.constexpr, BLOCK_K: tl.constexpr):
    pid_m = tl.program_id(0)
    pid_n = tl.program_id(1)
    rm = pid_m * BLOCK_M + tl.arange(0, BLOCK_M)
    rn = pid_n * BLOCK_N + tl.arange(0, BLOCK_N)
    rk = tl.arange(0, BLOCK_K)
    acc = tl.zeros((BLOCK_M, BLOCK_N), tl.float32)
    for k in range(0, K, BLOCK_K):
        a = tl.load(a_ptr + rm[:, None] * K + (k + rk)[None, :])
        b = tl.load(b_ptr + (k + rk)[:, None] * N + rn[None, :])
        acc += tl.dot(a, b)
    tl.store(c_ptr + rm[:, None] * N + rn[None, :], acc)


@triton.jit
def descriptor_copy_kernel(desc, out,
                           M: tl.constexpr, N: tl.constexpr,
                           BLOCK_M: tl.constexpr, BLOCK_N: tl.constexpr):
    block = desc.load([0, 0])
    rm = tl.arange(0, BLOCK_M)
    rn = tl.arange(0, BLOCK_N)
    tl.store(out + rm[:, None] * N + rn[None, :], block)


class FakeTensor:
    dtype = torch.float32

    @staticmethod
    def data_ptr():
        return 0


def entry_params(ptx):
    lines = []
    in_entry = False
    for line in ptx.splitlines():
        if ".visible .entry" in line:
            in_entry = True
        if in_entry:
            lines.append(line)
            if line.strip() == ")":
                break
    return "\n".join(lines)


def dump_case(name, compiled, output_dir):
    cubin = output_dir / f"{name}.cubin"
    ptx = output_dir / f"{name}.ptx"
    cubin.write_bytes(compiled.asm["cubin"])
    ptx.write_text(compiled.asm["ptx"])
    metadata = {
        key: value for key, value in compiled.metadata._asdict().items()
        if key != "target"
    }
    metadata["target"] = str(compiled.metadata.target)
    (output_dir / f"{name}.metadata.json").write_text(
        json.dumps(metadata, indent=2, default=str) + "\n")
    print(f"=== {name} ===")
    print("name:", compiled.name)
    print("metadata:", metadata)
    print("asm keys:", sorted(compiled.asm.keys()))
    print(entry_params(compiled.asm["ptx"]))
    for line in compiled.asm["ptx"].splitlines():
        if any(token in line for token in (".maxntid", ".reqntid", ".maxnreg",
                                           ".shared", ".param")):
            print(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("/tmp/triton-abi"))
    parser.add_argument("--blocks", action="store_true",
                        help="also attempt reduction and matmul kernels")
    parser.add_argument("--descriptor", action="store_true",
                        help="also attempt the TMA descriptor kernel")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    legacy = tuple(int(part) for part in triton.__version__.split(".")) < (3, 7)
    compile_options = {"ptx_version": 83} if legacy else {}
    # Triton 3.2 predates sm_120 in both its LLVM target list and bundled
    # ptxas. Its PTX body is accepted by CUDA 13.4 once the directive is
    # raised to a version that knows the target.
    if legacy:
        original_make_cubin = CUDABackend.make_cubin

        def make_cubin_compat(src, metadata, options, capability):
            src = src.replace(".version 8.3", ".version 8.8")
            return original_make_cubin(src, metadata, options, capability)

        CUDABackend.make_cubin = staticmethod(make_cubin_compat)

    n = 128
    ptr = lambda: MockTensor(torch.float32)
    add = add_kernel.warmup(ptr(), ptr(), ptr(), n, BLOCK=n, grid=(1,),
                            num_warps=4, num_stages=1, **compile_options)

    dump_case("add", add, args.output)

    scale = scale_kernel.warmup(
        ptr(), ptr(), n, 0.25, BLOCK=n, grid=(1,),
        num_warps=4, num_stages=1, **compile_options)
    dump_case("scale", scale, args.output)

    ids = ids_kernel.warmup(MockTensor(torch.int32), grid=(1,),
                            num_warps=1, num_stages=1, **compile_options)
    dump_case("ids", ids, args.output)

    if args.descriptor:
        desc = TensorDescriptor(FakeTensor(), [16, 16], [16, 1], [16, 16])
        descriptor = descriptor_copy_kernel.warmup(
            desc, ptr(), 16, 16, 16, 16,
            grid=(1,), num_warps=4, num_stages=1, **compile_options)
        dump_case("descriptor", descriptor, args.output)

    if args.blocks:
        reduce = affine_reduce_kernel.warmup(
            ptr(), ptr(), n, 0.25, BLOCK=n, grid=(1,),
            num_warps=4, num_stages=1, **compile_options)
        dump_case("reduce", reduce, args.output)

        M = N = K = 64
        matmul = matmul_kernel.warmup(
            ptr(), ptr(), ptr(), M, N, K, 32, 32, 32,
            grid=(1, 1), num_warps=4, num_stages=2, **compile_options)
        dump_case("matmul", matmul, args.output)


if __name__ == "__main__":
    main()
