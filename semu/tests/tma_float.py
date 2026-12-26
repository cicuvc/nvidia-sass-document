#!/usr/bin/env python3
"""Offline raw-bit regressions for TMA floating loads and stores."""
import argparse
import ctypes
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402
from tools.tma_helper import cuTensorMapEncodeTiled  # noqa: E402


CUDA = r"""
#include <cuda.h>
#include <cuda_runtime.h>

extern "C" __global__ void load_tile(const CUtensorMap* desc, unsigned* out) {
    __shared__ alignas(128) unsigned tile[64];
    __shared__ unsigned long long bar;
    if (!threadIdx.x) {
        unsigned b = __cvta_generic_to_shared(&bar);
        unsigned s = __cvta_generic_to_shared(tile);
        asm volatile(
            "mbarrier.init.shared::cta.b64 [%0], 1;\n"
            "fence.proxy.async.shared::cta;\n"
            "mbarrier.arrive.expect_tx.shared::cta.b64 _, [%0], 256;\n"
            "cp.async.bulk.tensor.2d.shared::cta.global.tile.mbarrier::complete_tx::bytes"
            " [%1], [%2, {0, 0}], [%0];\n"
            "{ .reg .pred ok; again: "
            "mbarrier.try_wait.parity.shared::cta.b64 ok, [%0], 0;\n"
            "@!ok bra again; }\n" :: "r"(b), "r"(s), "l"(desc) : "memory");
    }
    __syncthreads();
    out[threadIdx.x] = tile[threadIdx.x];
    out[threadIdx.x + 32] = tile[threadIdx.x + 32];
}

extern "C" __global__ void store_tile(const CUtensorMap* desc, const unsigned* input) {
    __shared__ alignas(128) unsigned tile[32];
    tile[threadIdx.x] = input[threadIdx.x];
    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");
    __syncthreads();
    if (!threadIdx.x) {
        unsigned s = __cvta_generic_to_shared(tile);
        asm volatile(
            "cp.async.bulk.tensor.2d.global.shared::cta.bulk_group [%0, {0, 0}], [%1];\n"
            "cp.async.bulk.commit_group;\n"
            "cp.async.bulk.wait_group 0;\n"
            :: "l"(desc), "r"(s) : "memory");
    }
}
"""

# Captured with the kernels above, one 32-thread CTA per direction and type
# on GB202. The second load row is outside the described tensor. TF32 ties,
# signed subnormals, overflows, infinities and both signs of NaN are explicit.
INPUT = struct.pack(
    "<32I", 0x3f800001, 0x3f800fff, 0x3f801000, 0x3f801001, 0x3f803000, 0xbf800fff,
    0xbf801000, 0xbf801001, 0x7f7fffff, 0xff7fffff, 0x80000000, 0x00000001,
    0x80000001, 0x00001000, 0x80001000, 0x007fefff, 0x007fffff, 0x807fffff,
    0x00800000, 0x80800000, 0x7f800000, 0xff800000, 0x7f800001, 0xff800001,
    0x7fc00000, 0x7fffffff, 0x7fffa000, 0xfffffffe, 0x7ffffffe, 0x7fc12345,
    0xffffffff, 0,
)
TF32 = struct.pack(
    "<32I", 0x3f800000, 0x3f800000, 0x3f800000, 0x3f802000, 0x3f804000, 0xbf800000,
    0xbf800000, 0xbf802000, 0x7f800000, 0xff800000, 0x80000000, 0x00000000,
    0x80000000, 0x00000000, 0x80000000, 0x007fe000, 0x00800000, 0x80800000,
    0x00800000, 0x80800000, 0x7f800000, 0xff800000, *([0x7fffe000] * 9), 0,
)
NAN_ROW = b"\xf7\x7f" * 64
# CUtensorMapDataType API values in order from FLOAT16 to TFLOAT32_FTZ.
WIDTH = {6: 2, 7: 4, 8: 8, 9: 2, 10: 4, 11: 4, 12: 4}


def prepare(arch, dtype, load):
    arena = Arena()
    base = arena.buffer(INPUT if load else bytes(128), INPUT)
    count = 128 // WIDTH[dtype]
    descriptor = ctypes.create_string_buffer(128)
    if cuTensorMapEncodeTiled(descriptor, dtype, 2, base.offset, [count, 1], [128],
                              [count, 2 if load else 1], [1, 1], oob=int(load)):
        raise ValueError(f"tensor map encoding failed for type {dtype}")
    desc = arena.buffer(descriptor.raw)
    if load:
        arg = arena.buffer(bytes(256), (TF32 if dtype in (11, 12) else INPUT) + NAN_ROW)
    else:
        arg = arena.buffer(INPUT)
    launch = Launch(arch, "load_tile" if load else "store_tile", (1, 1, 1), (32, 1, 1),
                    (1, 1, 1), 0, struct.pack("<QQ", desc.offset, arg.offset).hex(),
                    arena.segments, len(arena.before))
    return launch, arena


def compile_tile(root, arch, nvcc):
    src = root / "tma.cu"
    src.write_text(CUDA)
    binary = root / "tma.cubin"
    subprocess.run([nvcc, f"-arch=sm_{arch}", "--cubin", str(src),
                    "-o", str(binary)], check=True)
    return binary.read_bytes()


def h100_samples(root):
    blob = compile_tile(root, 90, "nvcc")
    for dtype in (6, 8, 12):
        launch, arena = prepare(90, dtype, True)
        path = root / f"tma_load_{dtype}"
        launch.save(path, blob, arena)
        params = bytes.fromhex(launch.params)
        yield path, (blob, launch.kernel, launch.grid, launch.block, 0,
                     [(True, params[:8]), (True, params[8:])], bytes(arena.before))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--nvcc", default="nvcc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for arch in (90, 100, 120):
            blob = compile_tile(root, arch, args.nvcc)
            for dtype in WIDTH:
                for load in (True, False):
                    launch, arena = prepare(arch, dtype, load)
                    launch.save(root, blob, arena)
                    for mode in ("precise", "fast", "mechanism"):
                        extra = ["--hazards=trap"] if mode == "mechanism" else []
                        try:
                            replay(args.cli, root, mode, extra)
                        except (AssertionError, RuntimeError) as error:
                            raise RuntimeError(f"sm{arch} {mode} {launch.kernel} type {dtype}") from error
            print(f"sm{arch} matched all TMA floating words in all modes")


if __name__ == "__main__":
    main()
