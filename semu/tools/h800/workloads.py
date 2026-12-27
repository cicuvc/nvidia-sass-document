"""Locally compiled standard PTX, CUDA and Triton kernels for a CUDA 12 driver."""
import itertools
import struct

from semu.tests import cluster_abi, matrix_sm120_half, nvcc_matrix, ptx_matrix, tma_float
from semu.tests.matrix_fragments import fragment
from semu.tests.wgmma_cases import PIPELINES
from semu.tools.h800 import arithmetic, barriers, floating, operators, transfers
from semu.tools.h800.compiler import assemble_ptx, compile_cuda
from semu.tools.h800.worker import digest
from semu.tools.triton_replay import Arena, Launch


def barrier(builder, tmp, args):
    for name, launch, code, arena, reads in barriers.samples():
        builder.add("barrier/" + name, launch, code, arena.before, arena.expected,
                    reads=reads, origin="converged")


def mma(builder, tmp, args):
    for case in itertools.chain(ptx_matrix.cases(90), ptx_matrix.selector_cases(90)):
        label = case.opcode + (case.selector_name if case.sparse else "")
        path = tmp / label
        ptx_matrix.compile_case(case, path, args.ptxas)
        params = bytes.fromhex(Launch.load(path).params)
        builder.saved("mma/" + label, path, ptrs=list(range(0, len(params), 8)), origin="NumPy")


def dmma_inputs(case):
    """Each surviving bit identifies a term added after the cancellation.

    K sweeps rotate the cancelling term across every physical output.
    The last CTA distinguishes a fused product from round-then-add.
    """
    import numpy as np

    m, k = case.m, case.k
    scale = np.exp2(np.arange(8, dtype=np.float64) - 4)
    for shift in range(k + 1):
        rows = np.arange(m)
        cancel = (rows + shift) % k
        if shift < k:
            a = np.tile(np.exp2(np.arange(k, dtype=np.float64)), (m, 1))
            a[rows, cancel] = -(2.0 ** 90)
            b = np.repeat(scale[:, None], k, axis=1)
            c = np.tile(scale * (2.0 ** 90), (m, 1))
            # A left-to-right sequence loses all terms before cancellation.
            d = ((1 << k) - (2 << cancel))[:, None] * scale
        else:
            a = np.zeros((m, k))
            a[rows, cancel] = 1.0 + 2.0 ** -27
            b = np.full((8, k), 1.0 - 2.0 ** -27)
            c = np.full((m, 8), -1.0)
            d = np.full((m, 8), -(2.0 ** -54))
        yield dict(a=fragment(a, "f64"), b=fragment(b, "f64"),
                   c=ptx_matrix.accumulator(c, "f64"), d=ptx_matrix.accumulator(d, "f64"))


def dmma(builder, tmp, args):
    for case in ptx_matrix.cases(90):
        if case.d != "f64":
            continue
        batches = list(dmma_inputs(case))
        source = ptx_matrix.ptx(case, batches[0], one_warp_per_cta=True)
        blob = assemble_ptx(tmp / "dmma.ptx", source, args.ptxas)
        arena = Arena()
        params = bytearray()
        for key in "abcd":
            data = b"".join(batch[key].tobytes() for batch in batches)
            ptr = arena.buffer(bytes([0xa9]) * len(data), data) if key == "d" else arena.buffer(data)
            params.extend(struct.pack("<Q", ptr.offset))
        launch = Launch(90, "probe", (len(batches), 1, 1), (32, 1, 1), (1, 1, 1), 0,
                        params.hex(), arena.segments, len(arena.before))
        builder.add(f"dmma/m{case.m}n8k{case.k}", launch, blob, arena.before, arena.expected,
                    ptrs=[0, 8, 16, 24], origin="ascending K with fused product")


def half(builder, tmp, args):
    # Identical fragments to GB202, using Hopper PTX spellings for FP8.
    probe = matrix_sm120_half
    code = assemble_ptx(tmp / "half.ptx", probe.source(arch=90), args.ptxas)
    data = probe.data()
    if digest(data) != probe.INPUT_SHA256:
        raise AssertionError("half inputs differ from the GB202 capture")
    values = probe.REFERENCE.read_bytes()
    ref = bytearray(data)
    for lane in range(len(data) // probe.BYTES_PER_LANE):
        start = lane * probe.BYTES_PER_LANE + 32
        ref[start:start+8] = values[lane*8:lane*8+8]
    arena = Arena()
    pos = arena.buffer(data, ref).offset
    launch = Launch(90, "probe", (1, 1, 1), (256, 1, 1), (1, 1, 1), 0,
                    struct.pack("<Q", pos).hex(), arena.segments, len(arena.before))
    # With 12.9 ptxas the two FP8 cases use F2FP, HMMA and HADD2 on
    # Hopper. Keep the native GB202 QMMA digest as a separate comparison.
    builder.add("half/rounding", launch, code, arena.before, None,
                origin="semu", gb202=digest(arena.expected))


def wgmma(builder, tmp, args):
    source = "\n".join(p.cuda() for p in PIPELINES)
    blob = compile_cuda(args.nvrtc, source)
    for probe in nvcc_matrix.hopper():
        if probe.source != "wgmma_matrix":
            continue
        probe.save(tmp, blob, 90)
        builder.saved("wgmma/" + probe.symbol, tmp,
                      ptrs=list(range(0, 8 * (1 + len(probe.inputs)), 8)), origin="NumPy")


def triton(builder, tmp, args):
    from semu.tools import triton_check

    for sample in triton_check.workloads():
        # The SM90 lowering zeroes the same shared bins from multiple
        # warps before the first BAR. Keep it in the CPU race corpus only.
        if sample[0] == "histogram":
            continue
        path = tmp / sample[0]
        abi = triton_check.compile_case(sample, 90, path)
        ptrs = [p.offset for p in abi.params if p.kind == "pointer"]
        builder.saved("triton/" + sample[0], path, ptrs=ptrs, shared=abi.shared, origin="NumPy")


def cluster(builder, tmp, args):
    # Only query compiled cluster coordinates. No cancellation or peer writes.
    grid = (4, 2, 2)
    for dims in ((1, 1, 1), (2, 1, 1), (2, 2, 1), (1, 1, 2)):
        src = cluster_abi.DIMS_CUDA
        text = src.replace("__global__ void ", f"__global__ void __cluster_dims__{dims} ")
        code = compile_cuda(args.nvrtc, text)
        arena = Arena()
        reference = cluster_abi.expected(grid, dims)
        pos = arena.buffer(b"\xdd" * len(reference), reference).offset
        launch = Launch(90, "dims", grid, (1, 1, 1), dims, 0, struct.pack("<Q", pos).hex(),
                        arena.segments, len(arena.before))
        builder.add("cluster/dims-" + "x".join(map(str, dims)), launch, code,
                    arena.before, arena.expected, origin="PTX coordinates")


def tma(builder, tmp, args):
    # The descriptor is an opaque pointer argument. NVRTC has no driver headers.
    source = tma_float.CUDA[tma_float.CUDA.index('extern "C"'):]
    source = source.replace("const CUtensorMap*", "const void*")
    # PTX 8.4 spells the load destination shared::cluster. The only
    # CTA uses its local shared address (rank 0).
    code = compile_cuda(args.nvrtc, source.replace("2d.shared::cta.", "2d.shared::cluster."))
    for dtype in tma_float.WIDTH:
        for load in (True, False):
            launch, arena = tma_float.prepare(90, dtype, load)
            desc, = struct.unpack_from("<Q", bytes.fromhex(launch.params))
            builder.add(f"tma/{launch.kernel}-{dtype}", launch, code, arena.before, arena.expected,
                        ptrs=[0, 8], tensor_map=desc, dtype=dtype, origin="GB202+B200")


def fp_controls(builder, tmp, args):
    for name, source, launch, arena, ops in floating.samples():
        code = assemble_ptx(tmp / (name + ".ptx"), source, args.ptxas)
        builder.add("float/" + name, launch, code, arena.before, None,
                    origin="semu", fields=[op for op, _, _ in ops])


def register_controls(builder, tmp, suite):
    for path, _ in suite.h100_samples(tmp, shared_only=True):
        name, probe = suite.H800_REPEATS[path.relative_to(tmp).as_posix()]
        builder.saved(name, path, origin="H100", probe=probe)


def register_permute(builder, tmp, args):
    from semu.tests import register_permute as suite
    register_controls(builder, tmp, suite)


def sparse_metadata(builder, tmp, args):
    from semu.tests import sparse_metadata as suite
    register_controls(builder, tmp, suite)


GENERATORS = {
    "arithmetic": arithmetic.prepare,
    "async": transfers.prepare,
    "barrier": barrier,
    "cluster": cluster,
    "dmma": dmma,
    "float": fp_controls,
    "half": half,
    "metadata": sparse_metadata,
    "mma": mma,
    "operators": operators.prepare,
    "permute": register_permute,
    "tma": tma,
    "triton": triton,
    "wgmma": wgmma,
}
