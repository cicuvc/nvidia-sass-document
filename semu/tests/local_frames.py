#!/usr/bin/env python3
"""Offline local-memory checks with optional one-thread SM120 comparisons.

The cubins in sizes() differ only in their frame metadata. Also run the repo's
real nvcc spill kernel and a generic-pointer kernel with an 8 KiB local frame.
Only the small special-register checks ever launch on a GPU, with --gpu.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["ASSEMBLER_ARCH"] = "sm120"
from assembler import assemble  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


def sizes():
    src = """#fn frame(out<8>) {
    #pragma MAXREG_COUNT(32)
    LDC.64 {R6,R7}, #param(out);[0:7:{}:4:1]
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[1:7:{}:4:1]
    LDC R8, c[0x0][0x37c];[2:7:{}:4:1]
    S2R R9, SR_LMEMHIOFF;[3:7:{}:5:1]
    S2R R10, SR_LMEMLOSZ;[4:7:{}:5:1]
    S2R R11, SR_LWINSZ;[5:7:{}:5:1]
    STG.E.128 desc[{UR4,UR5}][{R6,R7}], {R8,R9,R10,R11};[7:1:{0,1,2,3,4,5}:5:1]
    EXIT;[7:7:{1}:5:1]
    }"""
    original = assemble(src)
    # Values recorded from GB202 in increasing order in a fresh context.
    # A real driver can retain a larger per-context stack across launches.
    for n, lower in [(0, 0xfff9c0), (1024, 0xfff9c0), (1032, 0xfff9b0),
                     (1040, 0xfff9b0), (1056, 0xfff9a0), (1152, 0xfff940)]:
        blob = bytearray(original)
        for attribute in (0x11, 0x12):  # FRAME_SIZE, MIN_STACK_SIZE
            header = struct.pack("<BBH", 4, attribute, 8)
            if blob.count(header) != 1:
                raise ValueError("ambiguous frame attribute")
            struct.pack_into("<I", blob, blob.index(header) + 8, n)
        yield n, bytes(blob), struct.pack("<4I", 0xfffdc0, lower, 0, 0x1000000)


def native(blob):
    from assembler import CudaModule
    mod = CudaModule(blob)
    ptr = mod.devmem_alloc(16)
    try:
        mod.launch("frame", grid=(1,), block=(1,), args=[ptr])
        mod.synchronize()
        return mod.device_read(ptr, 16)
    finally:
        mod.devmem_free(ptr)


def run(cli, directory, blob, arch, name, threads, arena, params, *, keep_dir=None, label=None):
    launch = Launch(arch, name, (1, 1, 1), (threads, 1, 1), (1, 1, 1), 1024,
                    params.hex(), arena.segments, len(arena.before))
    launch.save(directory, blob, arena)
    for mode in ("precise", "fast", "mechanism"):
        replay(cli, directory, mode)
    if keep_dir is not None:
        # Publish only a complete case that passed all modes. Different
        # metadata samples may use the same symbol, so use an explicit label.
        target = keep_dir / f"sm{arch}" / (label or name)
        target.mkdir(parents=True)
        launch.save(target, blob, arena)


LOCAL_CU = r"""
#include <cstdint>

// Relocations into BSS, initialized data, and a pointer in initialized data.
__device__ int blank[32];
__device__ int seeded[32] = {17, 2, 5, 9};
__constant__ int fixed[8] = {3, 7, 13, 5, 17, 23, 29, 1};
__device__ int* tail = seeded + 2;
extern "C" __global__ void globals(int* out) {
    unsigned i = threadIdx.x;
    unsigned n = i & 7;
    atomicAdd(&blank[n], 2);
    seeded[i] += fixed[n];
    __syncthreads();
    out[i] = blank[n] + seeded[(i + 1) & 31] + *tail;
}

struct __align__(64) Table { unsigned data[32]; };

extern "C" __global__ void gridptr(unsigned* output, const __grid_constant__ Table x,
                                  const __grid_constant__ Table y) {
    const int i = threadIdx.x;
    unsigned a, b;
    asm volatile("ld.global.u32 %0,[%1];" : "=r"(a) : "l"(x.data + i));
    asm volatile("ld.global.u32 %0,[%1];" : "=r"(b) : "l"(y.data + i));
    output[i] = a;
    output[32 + i] = b;
    output[64 + i] = static_cast<unsigned>((uintptr_t)(y.data + i) - (uintptr_t)x.data);
}

extern "C" __global__ void use_frame(unsigned *out, unsigned start) {
    volatile unsigned local[2048];
    unsigned lane = threadIdx.x;
    unsigned i = (start + lane * 127u) & 2047u;
    local[i] = 0x12340000u + lane;
    unsigned value;
    asm volatile ("ld.u32 %0, [%1];" : "=r"(value) : "l"(&local[i]) : "memory");
    out[2 * lane] = value;
    asm volatile ("st.u32 [%0], %1;" :: "l"(&local[i]), "r"(0x7fffu - lane) : "memory");
    out[2 * lane + 1] = local[i];
}
"""


def nvcc_cases(nvcc, cli, arch, directory, keep_dir=None):
    source = directory / "frame.cu"
    source.write_text(LOCAL_CU)
    path = directory / "code.cubin"

    def compile_file(filename, *options):
        subprocess.run([nvcc, f"-arch=sm_{arch}", "--cubin", str(filename), *options,
                        "-o", str(path)], check=True)
        return path.read_bytes()

    n = 37  # exercise another warp, including an incomplete final one
    lane = np.arange(n, dtype=np.uint32)
    ref = np.stack([0x12340000 + lane, 0x7fff - lane], axis=1)
    arena = Arena()
    out = arena.buffer(bytes(ref.nbytes), ref.tobytes())
    code = compile_file(source)
    run(cli, directory, code, arch, "use_frame", n, arena,
        struct.pack("<QI", out.offset, 0), keep_dir=keep_dir)

    seeded = np.tile(np.array([3, 7, 13, 5, 17, 23, 29, 1], dtype="<i4"), 4)
    seeded[:4] += (17, 2, 5, 9)
    ref = 8 + np.roll(seeded, -1) + seeded[2]
    arena = Arena()
    out = arena.buffer(bytes(ref.nbytes), ref.tobytes())
    run(cli, directory, code, arch, "globals", 32, arena,
        struct.pack("<Q", out.offset), keep_dir=keep_dir)

    # 64-byte alignment is relative to the start of constant bank 0.
    # The parameter area starts at 0x210 on SM90 and 0x380 on Blackwell.
    first = 48 if arch == 90 else 64
    words = np.arange(64, dtype="<u4") * 0x10001
    ref = np.concatenate((words, 128 + np.arange(32, dtype="<u4") * 4))
    arena = Arena()
    out = arena.buffer(bytes(ref.nbytes), ref.tobytes())
    params = struct.pack("<Q", out.offset) + bytes(first - 8) + words.tobytes()
    run(cli, directory, code, arch, "gridptr", 32, arena, params, keep_dir=keep_dir)

    # Run exactly one loop iteration. Binary fractions plus integral offsets
    # make the references exact before FMA. The double product and sum are
    # representable before the single-precision rounding step.
    blob = compile_file(ROOT / "tests/spill_eiattr_probe.cu", "--maxrregcount=48")
    x = np.arange(96 * 256, dtype=np.float32).reshape(96, 256) % 31 / 8
    temp = x[:, :n].copy() + np.arange(1, 97, dtype=np.float32)[:, None]
    for i in range(96):
        factor = np.float32(1.0001) + np.float32(i) * np.float32(0.00001)
        temp[i] = temp[i].astype(np.float64) * float(factor) + temp[(i + 1) % 96]
    ref = np.add.accumulate(temp, axis=0)[-1]
    arena = Arena()
    data = arena.buffer(x.tobytes())
    out = arena.buffer(bytes(ref.nbytes), ref.tobytes())
    run(cli, directory, blob, arch, "spill_probe", n, arena,
        struct.pack("<QQI", data.offset, out.offset, 1), keep_dir=keep_dir)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--nvcc", default="nvcc")
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--keep-dir", type=Path,
                        help="save validated replay cases in a new or empty directory")
    args = parser.parse_args()
    if args.keep_dir is not None:
        if args.keep_dir.exists() and (not args.keep_dir.is_dir() or any(args.keep_dir.iterdir())):
            parser.error(f"--keep-dir must be new or empty: {args.keep_dir}")
        args.keep_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        for size, blob, expected in sizes():
            if args.gpu and native(blob) != expected:
                raise AssertionError(f"GB202 stack boundary mismatch for frame {size}")
            arena = Arena()
            ptr = arena.buffer(bytes(16), expected)
            run(args.cli, directory, blob, 120, "_Z5frame", 1, arena, struct.pack("<Q", ptr.offset),
                keep_dir=args.keep_dir, label=f"frame_{size}")
        print("matched SM120 local-frame register snapshots")
        for arch in (90, 100, 120):
            nvcc_cases(args.nvcc, args.cli, arch, directory, args.keep_dir)
            print(f"sm{arch} local memory, device variables, grid constants and spills matched in all modes")


if __name__ == "__main__":
    main()
