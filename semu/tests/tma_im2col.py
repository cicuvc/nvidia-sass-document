#!/usr/bin/env python3
"""Replay the Blackwell width-only IM2COL loads with nvcc, without a driver."""

import argparse
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


SOURCE = r"""
#include <cuda.h>
#include <cuda_runtime.h>

extern "C" __global__ void load_width(const CUtensorMap* desc, unsigned* out,
                                      unsigned expected, unsigned w, unsigned halo, unsigned offset) {
    __shared__ alignas(1024) unsigned tile[4096];
    __shared__ unsigned long long bar;
    for (int i = threadIdx.x; i < 4096; i += 32) tile[i] = 0xdddddddd;
    asm volatile("fence.proxy.async.shared::cta;" ::: "memory");
    __syncthreads();
    if (!threadIdx.x) {
        unsigned b = __cvta_generic_to_shared(&bar);
        unsigned s = __cvta_generic_to_shared(tile);
        asm volatile(
            "mbarrier.init.shared::cta.b64 [%0], 1;\n"
            "fence.proxy.async.shared::cta;\n"
            "mbarrier.arrive.expect_tx.shared::cta.b64 _, [%0], %3;\n"
            "cp.async.bulk.tensor.3d.im2col::w@SUFFIX@.shared::cta.global.mbarrier::complete_tx::bytes"
            " [%1], [%2, {0, %4, 1}], [%0], {%5, %6};\n"
            :: "r"(b), "r"(s), "l"(desc), "r"(expected), "r"(w),
               "h"(static_cast<unsigned short>(halo)), "h"(static_cast<unsigned short>(offset))
            : "memory");
        unsigned valid;
        #pragma unroll 1
        for (int i = 0; i < 64; ++i) {
            asm volatile("{ .reg .pred ok; mbarrier.try_wait.parity.shared::cta.b64 ok, [%1], 0, 512;\n"
                         "selp.u32 %0, 1, 0, ok; }" : "=r"(valid) : "r"(b) : "memory");
            if (valid) break;
        }
        out[4096] = valid;
    }
    __syncthreads();
    for (int i = threadIdx.x; i < 4096; i += 32) out[i] = tile[i];
}
"""

# GB202. Each tuple records the first word in successive unswizzled rows.
# None denotes an all-zero pixel. The rest of each 64-byte row stays intact.
#   W, lower, upper, pixels, halo, offset, stride, channels, first words
CASES = [
    (1, 0, 0, 8, 0, 0, 1, 4, [208, 224, 240, 256, 272, 288, 304, 320]),
    (8, 0, 0, 8, 0, 0, 1, 4, [320, 336, 352, 368, 384, 400, 416, 432]),
    (-2, 0, 0, 8, 0, 0, 1, 4, [None, None, 192, 208, 224, 240, 256, 272]),
    (1, 0, 0, 8, 2, 3, 1, 4, [256, 272, 288, 304, 320, 336, 352, 368, None, None]),
    (6, 0, 0, 8, 2, 3, 1, 4, [336, 352, 368, None, None, None, 432, 448, 464, 480]),
    (2, -1, -2, 8, 2, 3, 2, 8, [272, 304, 336, 368, 416, 448, 480, 512, 544, None]),
    (3, 1, -4, 10, 2, 3, 1, 8, [288, 304, 320, 336, 352, 448, 464, 480, 496, 512, 528, 544]),
]


def prepare(arch, case, fixed):
    w, lower, upper, pixels, halo, offset, step, channels, reference = case
    width = 160 if fixed else 12
    arena = Arena()
    base = arena.buffer(struct.pack("<8192I", *range(8192)))
    # Driver layout of cuTensorMapEncodeIm2colWide for a rank-3 uint32 map.
    words = [0] * 32
    words[:5] = [base.offset, 0, 0x4121, 4, 4 * width]
    words[8:11] = [15, width - 1, (2 if fixed else 4) - 1]
    words[13] = ((channels - 1) << 24) | ((step - 1) << 3)
    words[14] = (lower & 0xffff) | ((upper & 0xffff) << 16)
    words[15:19] = [pixels - 1, channels * pixels * 4, 0, 0x200]
    desc = arena.buffer(struct.pack("<32I", *words))
    expected = [0xdddddddd] * 4096 + [1]
    for row, first in enumerate(reference):
        for channel in range(channels):
            word = row * 16 + channel
            physical = word ^ ((word // 32 % 4) * 4)
            expected[physical] = 0 if first is None else first + channel
    output = arena.buffer(bytes(4097 * 4), struct.pack("<4097I", *expected))
    params = struct.pack("<QQ4I", desc.offset, output.offset, len(reference) * channels * 4,
                         w & 0xffffffff, halo, offset)
    launch = Launch(arch, "load_width", (1, 1, 1), (32, 1, 1), (1, 1, 1), 0, params.hex(),
                    arena.segments, len(arena.before))
    return launch, arena


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--nvcc", default="nvcc")
    args = parser.parse_args()
    # W128 uses four overlapping segments and ignores the descriptor's count.
    starts = [(160 + i * 32 + j + 3) * 16 for i in range(4) for j in range(34)]
    fixed_cases = [(0, 0, 0, 8, 2, 3, 1, 4, starts)]
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        source, binary = root / "width.cu", root / "width.cubin"
        for arch, fixed in [(100, False), (120, False), (100, True)]:
            source.write_text(SOURCE.replace("@SUFFIX@", "::128" if fixed else ""))
            subprocess.run([args.nvcc, f"-arch=sm_{arch}a", "--cubin", str(source),
                            "-o", str(binary)], check=True)
            cases = fixed_cases if fixed else CASES
            for case in cases:
                launch, arena = prepare(arch, case, fixed)
                launch.save(root, binary.read_bytes(), arena)
                for mode in ("precise", "fast", "mechanism"):
                    extra = ["--hazards=trap"] if mode == "mechanism" else []
                    try:
                        replay(args.cli, root, mode, extra)
                    except (AssertionError, RuntimeError) as e:
                        raise AssertionError(f"sm{arch} {fixed=} {case[:8]} {mode}") from e
            print(f"sm{arch} {len(cases) * 3} IM2COL.W{'128' if fixed else ''} replays passed")


if __name__ == "__main__":
    main()
