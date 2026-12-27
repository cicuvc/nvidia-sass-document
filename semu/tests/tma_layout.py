#!/usr/bin/env python3
"""Compile and replay Blackwell TMA packing and shared layout probes on CPU."""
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

extern "C" __global__ void load_packed(const CUtensorMap* desc, unsigned* out,
                                        unsigned expected, unsigned x, unsigned y) {
    __shared__ alignas(1024) unsigned tile[256];
    __shared__ unsigned long long bar;
    for (int i = threadIdx.x; i < 256; i += 32) tile[i] = 0xdddddddd;
    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");
    __syncthreads();
    if (!threadIdx.x) {
        unsigned b = __cvta_generic_to_shared(&bar);
        unsigned s = __cvta_generic_to_shared(tile);
        asm volatile(
            "mbarrier.init.shared::cta.b64 [%0], 1;\n"
            "fence.proxy.async.shared::cta;\n"
            "mbarrier.arrive.expect_tx.shared::cta.b64 _, [%0], %3;\n"
            "cp.async.bulk.tensor.2d.shared::cta.global.tile.mbarrier::complete_tx::bytes"
            " [%1], [%2, {%4, %5}], [%0];\n"
            :: "r"(b), "r"(s), "l"(desc), "r"(expected), "r"(x), "r"(y) : "memory");
        unsigned valid;
        for (int i = 0; i < 64; ++i) {
            asm volatile("{ .reg .pred ok; mbarrier.try_wait.parity.shared::cta.b64 ok, [%1], 0, 512;\n"
                         "selp.u32 %0, 1, 0, ok; }" : "=r"(valid) : "r"(b) : "memory");
            if (valid) break;
        }
        out[256] = valid;
        out[257] = s;
    }
    __syncthreads();
    for (int i = threadIdx.x; i < 256; i += 32) out[i] = tile[i];
}

extern "C" __global__ void store_packed(const CUtensorMap* desc, const unsigned* input, unsigned x, unsigned y) {
    __shared__ alignas(1024) unsigned tile[256];
    for (int i = threadIdx.x; i < 256; i += 32) tile[i] = input[i];
    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");
    __syncthreads();
    if (!threadIdx.x) {
        unsigned s = __cvta_generic_to_shared(tile);
        asm volatile(
            "cp.async.bulk.tensor.2d.global.shared::cta.bulk_group [%0, {%2, %3}], [%1];\n"
            "cp.async.bulk.commit_group;\n"
            "cp.async.bulk.wait_group 0;\n"
            :: "l"(desc), "r"(s), "r"(x), "r"(y) : "memory");
    }
}
"""

# Driver data type, width in elements and in global bytes per 128-byte shared row.
ROWS = {2: (32, 128), 13: (256, 128), 14: (128, 64), 15: (128, 96)}
# Word permutations in the eight physical rows of a 1 KiB-aligned tile.
# The extra odd-line exchange in mode 5 swaps the two adjacent 8-byte halves.
XOR = {0: [0], 3: [0, 4, 8, 12, 16, 20, 24, 28], 4: [0, 8, 16, 24],
       5: [0, 10, 16, 26], 6: [0, 16]}


def permute(tile, swizzle):
    masks = XOR[swizzle]
    return b"".join(tile[4 * (i ^ masks[(i // 32) % len(masks)]):][:4] for i in range(256))


def expected_load(source, dtype, swizzle):
    tile = bytearray(b"\xdd" * 1024)
    # GB202 did not change the unspecified padding bytes.
    payload = ROWS[dtype][1] // 8
    for row in range(8):
        for group in range(8):
            src = row * 128 + group * payload
            dst = row * 128 + group * 16
            tile[dst:dst + payload] = source[src:src + payload]
    return permute(tile, swizzle) + struct.pack("<2I", 1, 1024)


def expected_store(source, dtype, swizzle):
    tile = permute(source, swizzle)
    if dtype != 15:
        return tile
    output = bytearray(b"\xdd" * 1024)
    for row in range(8):
        values = tile[row * 128:(row + 1) * 128]
        bits = sum((v & 63) << (i * 6) for i, v in enumerate(values))
        output[row * 128:row * 128 + 96] = bits.to_bytes(96, "little")
    return bytes(output)


def prepare(arch, dtype, swizzle, load):
    arena = Arena()
    width, row_bytes = ROWS[dtype]
    if load:
        source = struct.pack("<256I", *range(256))
        base = arena.buffer(source)
        other = arena.buffer(bytes(1032), expected_load(source, dtype, swizzle))
    else:
        source = bytes(range(256)) * 4
        base = arena.buffer(b"\xdd" * 1024, expected_store(source, dtype, swizzle))
        other = arena.buffer(source)
    buf = ctypes.create_string_buffer(128)
    if cuTensorMapEncodeTiled(buf, dtype, 2, base.offset, [width, 8], [128], [width, 8],
                              [1, 1], swizzle=swizzle):
        raise ValueError("cannot build tensor map")
    desc = arena.buffer(buf.raw)
    params = struct.pack("<QQ", desc.offset, other.offset)
    if load:
        params += struct.pack("<I", row_bytes * 8)
    params += struct.pack("<II", 0, 0)
    launch = Launch(arch, "load_packed" if load else "store_packed", (1, 1, 1), (32, 1, 1),
                    (1, 1, 1), 0, params.hex(), arena.segments, len(arena.before))
    return launch, arena


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--nvcc", default="nvcc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / "pack.cu"
        src.write_text(CUDA)
        binary = root / "pack.cubin"
        for arch in (100, 120):
            subprocess.run([args.nvcc, f"-arch=sm_{arch}", "--cubin", str(src),
                            "-o", str(binary)], check=True)
            count = 0
            for dtype in ROWS:
                for load in (True, False):
                    if dtype == 14 and not load:
                        continue
                    swizzles = [0, 3, 4]
                    if load and dtype == 2:
                        swizzles.append(5)
                    if not load:
                        swizzles.append(6)
                    for swizzle in swizzles:
                        launch, arena = prepare(arch, dtype, swizzle, load)
                        launch.save(root, binary.read_bytes(), arena)
                        for mode in ("precise", "fast", "mechanism"):
                            extra = ["--hazards=trap"] if mode == "mechanism" else []
                            try:
                                replay(args.cli, root, mode, extra)
                            except (AssertionError, RuntimeError) as e:
                                raise RuntimeError(f"sm{arch} {launch.kernel} {mode} "
                                                   f"dtype={dtype} swizzle={swizzle}") from e
                            count += 1
            print(f"sm{arch} {count} TMA layout cases passed")


if __name__ == "__main__":
    main()
