"""Small, deterministic numerical and SM100-only launches for the B200 kit."""
from pathlib import Path
import struct
import subprocess

import numpy as np

from semu.tests import (cluster_abi, h100_reference, matrix_scaled_dot, nvcc_matrix, probe_sfu,
                        ptx_fp64, tma_float, tmem_transfers)
from semu.tools import triton_check
from semu.tools.triton_replay import Arena, Launch

TESTS = Path(nvcc_matrix.__file__).parent


def add_triton(builder, suite, name, path, abi, **meta):
    ptrs = [f.offset for f in abi.params if f.kind == "pointer"]
    builder.saved(suite, name, path, ptrs=ptrs, shared=abi.shared, **meta)


def triton(builder):
    # Keep both hardware hashes for classifying the one case in which
    # the two existing captures disagree.
    for case in matrix_scaled_dot.CASES:
        path = builder.tmp / case.key
        abi = matrix_scaled_dot.prepare_sample(case, 100, path)
        add_triton(builder, "scaled", case.key, path, abi, origin="FDA",
                   input_hash=case.digest, h100=case.h100_output,
                   gb202=case.gb202_output or case.h100_output,
                   shape=[case.m, case.n], coordinate=case.coordinate)
    for sample in triton_check.workloads():
        name = sample[0]
        if name.startswith("dot_mxfp4"):
            continue
        path = builder.tmp / name
        abi = triton_check.compile_case(sample, 100, path)
        add_triton(builder, "triton", name, path, abi, origin="NumPy")

    # Use exactly the three random arrays used in the H100 differential.
    with np.load(h100_reference.REFERENCE) as ref:
        for path, payload in h100_reference.prepare_samples(builder.tmp / "random", arch=100):
            if not path.name.startswith("dot_"):
                continue
            cubin, _, _, _, shared, params, initial = payload
            desc = Launch.load(path)
            if h100_reference.input_digest(initial, desc) != ref[path.name + "_sha256"].item():
                raise ValueError("H100 reference input mismatch")
            if not all(ptr and len(data) == 8 for ptr, data in params):
                raise ValueError("expected aligned pointer arguments")
            off, size = desc.segments[2]
            expected = initial[:off] + ref[path.name].tobytes() + initial[off+size:]
            builder.add("triton", "random-" + path.name, desc, cubin, initial, expected,
                        ptrs=list(range(0, len(params) * 8, 8)), shared=shared, origin="H100")


def floating(builder):
    path = builder.tmp / "sfu"
    probe_sfu.prepare_case(100, path)
    builder.saved("float", "mufu", path, origin="GB202", ops=[op for op, _ in probe_sfu.TESTS],
                  stride=probe_sfu.STRIDE)
    for capture in ((ptx_fp64.arithmetic, 64, 64, 24, 8),
                    (ptx_fp64.conversions, 32, 256, 8, 29)):
        name = "fp64-" + capture[0].__name__
        path = builder.tmp / name
        path.mkdir()
        ptx_fp64.prepare(100, "ptxas", path, *capture)
        builder.saved("float", name, path, origin="H100+GB202")


def tensor(builder):
    for case in tmem_transfers.cases():
        path = builder.tmp / case.name
        case.compile(path, "ptxas")
        builder.saved("tmem", case.name, path, origin="TMEM permutation")
    compiled = {}
    for probe in nvcc_matrix.blackwell(all_ws=False, all_pairs=True):
        if probe.source not in ("tcgen05_pair", "tcgen05_kinds"):
            continue
        name = probe.symbol + probe.suffix
        if any(fmt in name for fmt in ("e2m3", "e3m2", "mx4", "nv4")):
            continue
        if probe.source not in compiled:
            src = TESTS / (probe.source + ".cu")
            dest = builder.tmp / (probe.source + ".cubin")
            subprocess.run(["nvcc", "--cubin", "-std=c++20", "-O3", "-arch=sm_100a",
                            str(src), "-o", str(dest)], check=True)
            compiled[probe.source] = dest.read_bytes()
        path = builder.tmp / name
        probe.save(path, compiled[probe.source], 100)
        desc = Launch.load(path)
        ptrs = [0]
        pos = 8
        for arg in probe.inputs:
            if isinstance(arg, np.ndarray):
                ptrs.append(pos)
                pos += 8
            else:
                pos += 4
        if pos != len(bytes.fromhex(desc.params)):
            raise ValueError("tcgen05 ABI mismatch")
        # These modules use static shared memory and static __cluster_dims__.
        # The simulator reserves extra address space for SASS shared offsets.
        builder.saved("pair" if probe.cluster == 2 else "umma", name, path,
                      ptrs=ptrs, origin="NumPy", source=probe.source)


def tiles(builder):
    blob = tma_float.compile_tile(builder.tmp, 100, "nvcc")
    for dtype in tma_float.WIDTH:
        for load in (True, False):
            launch, arena = tma_float.prepare(100, dtype, load)
            desc, = struct.unpack_from("<Q", bytes.fromhex(launch.params))
            builder.add("tma", f"{launch.kernel}-{dtype}", launch, blob,
                        arena.before, arena.expected, ptrs=[0, 8], tensor_map=desc,
                        origin="TMA floating tile")


def clusters(builder):
    def add(name, symbol, code, grid, dims, reference, origin):
        arena = Arena()
        ptr = arena.buffer(b"\xcd" * len(reference), reference)
        desc = Launch(100, symbol, grid, (1, 1, 1), dims, 0, struct.pack("<Q", ptr.offset).hex(),
                      arena.segments, len(arena.before))
        builder.add("cluster", name, desc, code, arena.before, arena.expected, origin=origin)

    for size in (1, 2, 4):
        code, expected = cluster_abi.gb202(size, arch=100)
        add(f"cga-{size}", "_Z3cga", code, (4, 1, 1), (size, 1, 1), expected, "GB202")
    src = builder.tmp / "cluster.cu"
    dst = src.with_suffix(".cubin")
    for dims in ((2, 1, 1), (2, 2, 1), (1, 1, 2)):
        # Bake in the launch contract so cuLaunchKernel can launch these
        # exactly like the paired tcgen05 images, without dynamic attributes.
        src.write_text(cluster_abi.CUDA.replace("__global__ void ", f"__global__ void __cluster_dims__{dims} "))
        subprocess.run(["nvcc", "--cubin", "-arch=sm_100", str(src), "-o", str(dst)], check=True)
        code = dst.read_bytes()
        grid = (4, 2, 2)
        key = "dims-" + "x".join(map(str, dims))
        add(key, "dims", code, grid, dims, cluster_abi.expected(grid, dims), "PTX coordinates")
        if dims[2] == 2:
            peer = struct.pack("<16I", *(1 + (i ^ 8) for i in range(16)))
            add("peer-z", "read_peer", code, grid, dims, peer, "adjacent Z plane")


def prepare(builder):
    floating(builder)
    triton(builder)
    tiles(builder)
    clusters(builder)
    tensor(builder)
