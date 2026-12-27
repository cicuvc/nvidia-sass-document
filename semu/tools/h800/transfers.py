"""Positive copy and reduction controls, all using synchronous completion points."""
import struct

from semu.tests import cluster_abi, memory_order
from semu.tests.tma_float import INPUT
from semu.tools.h800.compiler import assemble_ptx, compile_cuda
from semu.tools.triton_replay import Arena, Launch

HEADER = ".version 8.8\n.target sm_90a\n.address_size 64\n"
BULK = """
.visible .entry bulk(.param .u64 input, .param .u64 output) {
    .shared .align 128 .b8 tile[128];
    .reg .u32 t, dst, offset, value;
    .reg .u64 ptr, out;
    .reg .pred skip;
    ld.param.u64 ptr, [input];
    ld.param.u64 out, [output];
    mov.u32 t, %tid.x;
    mov.u32 dst, tile;
    mad.wide.u32 ptr, t, 4, ptr;
    mad.lo.u32 offset, t, 4, dst;
    ld.global.u32 value, [ptr];
    st.shared.u32 [offset], value;
    fence.proxy.async.shared::cta;
    bar.sync 0;
    setp.ne.u32 skip, t, 0;
    @skip bra done;
    OP [out], [dst], 128;
    cp.async.bulk.commit_group;
    cp.async.bulk.wait_group 0;
done:
    ret;
}
"""


def two_pointers(builder, args, tmp, name, symbol, source, src, dst, result):
    code = assemble_ptx(tmp / "copy.ptx", HEADER + source, args.ptxas)
    arena = Arena()
    start = arena.buffer(src).offset
    end = arena.buffer(dst, result).offset
    launch = Launch(90, symbol, (1, 1, 1), (32, 1, 1), (1, 1, 1), 0,
                    struct.pack("<QQ", start, end).hex(), arena.segments, len(arena.before))
    builder.add("async/" + name, launch, code, arena.before, None if result is None else arena.expected,
                ptrs=[0, 8], origin="semu" if result is None else "Python")


def prepare(builder, tmp, args):
    # One warp. Read only the older group after wait_group 1 and the
    # newer group after wait_group 0. PTX also requests warp synchronization.
    src = struct.pack("<64I", *range(1, 65))
    want = struct.pack("<64I", *(1 + (i ^ 16) for i in range(64)))
    two_pointers(builder, args, tmp, "copy-groups", "both", memory_order.copy_groups("both", False),
                 src, bytes(256), want)

    # Read through a mapped shared address only between cluster barriers.
    for dims, step in (((2, 1, 1), 1), ((1, 2, 1), 4), ((1, 1, 2), 8)):
        grid = (4, 2, 2)
        source = cluster_abi.PEER_CUDA.replace(
            "__global__ void ", f"__global__ void __cluster_dims__{dims} ")
        blob = compile_cuda(args.nvrtc, source)
        arena = Arena()
        result = struct.pack("<16I", *(1 + (i ^ step) for i in range(16)))
        pos = arena.buffer(bytes(len(result)), result).offset
        launch = Launch(90, "read_peer", grid, (1, 1, 1), dims, 0, struct.pack("<Q", pos).hex(),
                        arena.segments, len(arena.before))
        builder.add("async/peer-" + "x".join(map(str, dims)), launch, blob,
                    arena.before, arena.expected, origin="cluster rank xor 1")

    copy = "cp.async.bulk.global.shared::cta.bulk_group"
    two_pointers(builder, args, tmp, "bulk-copy", "bulk", BULK.replace("OP", copy),
                 INPUT, bytes(128), INPUT)
    # One reduction into the host-initialized destination. Include signed
    # zeros, NaNs, extrema and denormals without concurrent contributors.
    src = struct.unpack("<32I", INPUT)
    dst = (*src[1::2], *src[::2])
    for op in ("add.u32", "xor.b32", "min.s32", "add.f32", "add.f64",
               "add.noftz.f16", "add.noftz.bf16", "min.f16", "max.bf16"):
        inst = "cp.reduce.async.bulk.global.shared::cta.bulk_group." + op
        result = None
        if op in ("add.u32", "xor.b32", "min.s32"):
            def signed(x):
                return (x ^ 0x80000000) - 0x80000000
            fn = {"add.u32": lambda a, b: (a + b) & 0xffffffff,
                  "xor.b32": lambda a, b: a ^ b,
                  "min.s32": lambda a, b: min(a, b, key=signed)}[op]
            result = struct.pack("<32I", *map(fn, src, dst))
        two_pointers(builder, args, tmp, "bulk-" + op, "bulk", BULK.replace("OP", inst),
                     INPUT, struct.pack("<32I", *dst), result)
