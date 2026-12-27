#!/usr/bin/env python3
"""CPU replay of the cluster ABI and GB202 register observations."""
import argparse
import itertools
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import assemble  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, execute, replay  # noqa: E402


# Use PTX special registers so the native compiler chooses every CB0 offset
# and the addressing sequence, including indexed loads on Blackwell.
DIMS_CUDA = r"""
extern "C" __global__ void dims(unsigned* output) {
    unsigned i = blockIdx.x + gridDim.x * (blockIdx.y + gridDim.y * blockIdx.z);
    unsigned* dst = output + 11 * i;
    unsigned v;
#define GET(reg) asm volatile("mov.u32 %0, %%" #reg ";" : "=r"(v)); *dst++ = v
    GET(cluster_nctarank);
    GET(nclusterid.x);
    GET(nclusterid.y);
    GET(nclusterid.z);
    GET(cluster_ctarank);
    GET(clusterid.x);
    GET(clusterid.y);
    GET(clusterid.z);
    GET(cluster_nctaid.x);
    GET(cluster_nctaid.y);
    GET(cluster_nctaid.z);
}
"""

PEER_CUDA = r"""
// In a cluster spanning Z the corresponding peers are a full grid plane
// apart. Make a remote generic load after a release/acquire rendezvous.
extern "C" __global__ void read_peer(unsigned* output) {
    __shared__ unsigned value;
    unsigned i = blockIdx.x + gridDim.x * (blockIdx.y + gridDim.y * blockIdx.z);
    unsigned rank, mapped, peer;
    asm("mov.u32 %0, %%cluster_ctarank;" : "=r"(rank));
    value = i + 1;
    asm volatile("barrier.cluster.arrive; barrier.cluster.wait;" ::: "memory");
    asm volatile("mapa.shared::cluster.u32 %0, %1, %2;"
                 : "=r"(mapped) : "r"((unsigned)__cvta_generic_to_shared(&value)), "r"(rank ^ 1));
    asm volatile("ld.shared::cluster.u32 %0, [%1];" : "=r"(peer) : "r"(mapped) : "memory");
    output[i] = peer;
    asm volatile("barrier.cluster.arrive; barrier.cluster.wait;" ::: "memory");
}
"""

CUDA = DIMS_CUDA + PEER_CUDA


def expected(grid, cluster):
    data = bytearray()
    counts = [g // c for g, c in zip(grid, cluster)]
    for z, y, x in itertools.product(*map(range, reversed(grid))):
        rank = x % cluster[0] + cluster[0] * (y % cluster[1] + cluster[1] * (z % cluster[2]))
        coord = [i // c for i, c in zip((x, y, z), cluster)]
        data.extend(struct.pack("<11I", math.prod(cluster), *counts, rank, *coord, *cluster))
    return data


def check(cli, root, name, blob, arch, grid, cluster, reference):
    arena = Arena()
    pointer = arena.buffer(bytes(len(reference)), reference)
    launch = Launch(arch, name, grid, (1, 1, 1), cluster, 0, struct.pack("<Q", pointer.offset).hex(),
                    arena.segments, len(arena.before))
    launch.save(root, blob, arena)
    for mode in ("precise", "fast", "mechanism"):
        for workers in (1, 3):
            report = replay(cli, root, mode, [f"--workers={workers}"])
            expected_workers = 1 if mode == "mechanism" else min(workers, math.prod(grid) // math.prod(cluster))
            if report["workers"] != expected_workers:
                raise AssertionError((arch, mode, grid, cluster, report["workers"], expected_workers))


def cancel(cli, root, nvcc, arch):
    # PTX query_cancel.get_first_ctaid returns rank zero's coordinates.
    # The owner of a claim can vary across workers. Every cluster must be
    # either executed or canceled exactly once, with matching broadcasts.
    cubin = root / "cancel.cubin"
    subprocess.run([nvcc, f"-arch=sm_{arch}a", "--cubin", str(Path(__file__).with_name("cluster_cancel.cu")),
                    "-o", str(cubin)], check=True)
    arena = Arena()
    initial = root / "cancel.bin"
    output = arena.buffer(b"\xdd" * 96)
    initial.write_bytes(arena.before)
    launch = Launch(arch, "steal", (3, 4, 2), (1, 1, 1), (1, 2, 1), 0,
                    struct.pack("<Q", output.offset).hex(), arena.segments, len(arena.before))
    rank0 = [x + y * 3 + z * 12 for z in range(2) for y in (0, 2) for x in range(3)]
    for mode in ("precise", "fast", "mechanism"):
        for workers in (1, 3):
            data, report = execute(cli, launch, cubin, initial, mode, [f"--workers={workers}"])
            start = output.offset
            if data[:start] != arena.before[:start] or data[start+96:] != arena.before[start+96:]:
                raise AssertionError("cluster cancellation wrote outside output")
            values = struct.unpack_from("<24I", data, start)
            claimed, executed = [], []
            for i in rank0:
                if values[i] != values[i + 3]:
                    raise AssertionError(f"inconsistent broadcast at CTA {i}, got {values}")
                if values[i] != 0xdddddddd:
                    executed.append(i)
                    if values[i]:
                        claimed.append(values[i] - 1)
            if sorted(executed + claimed) != rank0:
                raise AssertionError(f"lost or duplicate cluster, {executed=} {claimed=}")
            if mode == "mechanism":
                if claimed or report["workers"] != 1:
                    raise AssertionError("a fully resident grid cannot steal work")
            elif workers == 1 and claimed != rank0[1::2]:
                raise AssertionError(f"unexpected one-worker assignment {claimed}")


def gb202(size, arch=120):
    # One thread per block, grid.x = 4. Measured independently on GB202.
    # The indexed read below also checks unsigned offset addition modulo 2^32.
    pragma = "" if size == 1 else f"#pragma CLUSTER({size},1,1)"
    blob = assemble("""#fn cga(out<8>) {
    #pragma MAXREG_COUNT(32)
    _CLUSTER_
    LDC.64 {R6,R7}, #param(out);[0:7:{}:4:1]
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[1:7:{}:4:1]
    S2R R0, SR_CTAID.X;[2:7:{}:4:1]
    CS2R.32 R8, SR_CgaSize;[7:7:{}:8:1]
    S2R R9, SR_CgaCtaId;[3:7:{}:4:1]
    LDC R10, c[0x0][0x2cc];[4:7:{}:4:1]
    LDC R11, c[0x0][0x36c];[5:7:{}:4:1]
    IMAD R6, R0, 0x20, R6;[7:7:{0,2}:8:1]
    STG.E.128 desc[{UR4,UR5}][{R6,R7}], {R8,R9,R10,R11};[7:1:{1,3,4,5}:5:1]
    UMOV UR8, 0xffffff60;[7:7:{}:8:1]
    LDC R12, c[0x0][0x220];[0:7:{}:4:1]
    LDC R13, c[0x0][0x2c0];[2:7:{}:4:1]
    S2R R14, SR_CgaSize;[3:7:{}:4:1]
    LDCU UR8, c[0x0][UR8+0x2b0];[4:7:{}:4:1]
    MOV R15, UR8;[7:7:{4}:8:1]
    STG.E.128 desc[{UR4,UR5}][{R6,R7}+0x10], {R12,R13,R14,R15};[7:1:{0,2,3}:5:1]
    EXIT;[7:7:{1}:5:1]
}""".replace("_CLUSTER_", pragma), arch=f"sm{arch}", strict_deps=True)
    data = b"".join(struct.pack("<8I", 0, i % size, size, int(size > 1),
                                4, 4 // size, 0, 0x3f800000) for i in range(4))
    return blob, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--nvcc", default="nvcc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for size in (1, 2, 4):
            code, reference = gb202(size)
            check(args.cli, root, "_Z3cga", code, 120, (4, 1, 1), (size, 1, 1), reference)
        src = root / "dims.cu"
        src.write_text(CUDA)
        path = root / "dims.cubin"
        grid = (4, 2, 2)
        for arch in (90, 100, 120):
            subprocess.run([args.nvcc, f"-arch=sm_{arch}", "--cubin", str(src),
                            "-o", str(path)], check=True)
            for shape in ((1, 1, 1), (2, 1, 1), (2, 2, 1), (1, 1, 2)):
                check(args.cli, root, "dims", path.read_bytes(), arch, grid, shape,
                      expected(grid, shape))
            if arch in (90, 100):
                large = (4, 4, 1)
                check(args.cli, root, "dims", path.read_bytes(), arch, (8, 4, 1), large,
                      expected((8, 4, 1), large))
            peers = [i + 1 + (8 if (i // 8) % 2 == 0 else -8) for i in range(32)]
            check(args.cli, root, "read_peer", path.read_bytes(), arch, (4, 2, 4), (1, 1, 2),
                  struct.pack("<32I", *peers))
            if arch >= 100:
                cancel(args.cli, root, args.nvcc, arch)
            print(f"sm{arch} cluster ranks, counts, dimensions and coordinates matched in all modes")


if __name__ == "__main__":
    main()
