#!/usr/bin/env python3
"""Replay compiler-native and runtime-assisted multicast PTX on the CPU."""
import argparse
import ctypes
from math import prod
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402
from tools.tma_helper import cuTensorMapEncodeIm2col, cuTensorMapEncodeTiled  # noqa: E402

CASES = [(0, False), *((n, False) for n in range(1, 6)), *((n, True) for n in range(3, 6))]


def name(rank, im2col):
    return f"mc_{'im2col' if im2col else 'tile'}_{rank}" if rank else "mc_linear"


def entry(rank, im2col, hint):
    # One issuing thread, one thread per receiver. Every cluster member
    # seeds a different sentinel to detect accidental local-only transfers.
    suffix = ".mbarrier::complete_tx::bytes.multicast::cluster"
    policy = "createpolicy.fractional.L2::evict_first.b64 policy, 0.5;" if hint else ""
    if hint:
        suffix += ".L2::cache_hint"
    tail = ", m, policy;" if hint else ", m;"
    op = f"cp.async.bulk.shared::cluster.global{suffix} [buf], [src], 64, [bar]{tail}"
    coords = [0] * (rank - 1) + [1] if im2col else [4] + [1] * (rank - 1)
    offsets = [1, 2, 1][:rank - 2] if im2col else []
    code = "\n".join(f"    mov.u32 x{i}, {v};" for i, v in enumerate(coords))
    shifts = "\n".join(f"    mov.u16 o{i}, {v};" for i, v in enumerate(offsets))
    if rank:
        mode = "im2col" if im2col else "tile"
        group = "{" + ", ".join(f"x{i}" for i in range(rank)) + "}"
        args = ", {" + ", ".join(f"o{i}" for i in range(rank - 2)) + "}" if im2col else ""
        op = (f"cp.async.bulk.tensor.{rank}d.shared::cluster.global.{mode}{suffix} "
              f"[buf], [src, {group}], [bar]{args}{tail}")
    fill = "\n".join(f"    st.shared.u32 [buf+{i * 4}], value;" for i in range(16))
    store = "\n".join(f"    ld.shared.u32 value, [buf+{i * 4}]; st.global.u32 [out+{i * 4}], value;"
                      for i in range(16))
    return f"""
.visible .entry {name(rank, im2col)}(.param .u64 source, .param .u64 sink, .param .u32 ranks,
                                    .param .u32 issuer)
.explicitcluster
{{
    .shared .align 128 .b8 tile[64];
    .shared .align 8 .b64 signal;
    .reg .b64 src, out, token, policy;
    .reg .b32 rank, mask, lane, buf, bar, value, x<5>;
    .reg .b16 m, o<3>;
    .reg .pred send, receive, done;
    ld.param.u64 src, [source];
    ld.param.u64 out, [sink];
    ld.param.u32 mask, [ranks];
    ld.param.u32 lane, [issuer];
    cvt.u16.u32 m, mask;
    mov.u32 rank, %cluster_ctarank;
    setp.eq.u32 send, rank, lane;
    mov.u32 value, 1;
    shl.b32 value, value, rank;
    and.b32 value, value, mask;
    setp.ne.u32 receive, value, 0;
    mov.u32 buf, tile;
    mov.u32 bar, signal;
    add.u32 value, rank, 0x70000000;
{fill}
    mbarrier.init.shared::cta.b64 [bar], 1;
    fence.mbarrier_init.release.cluster;
    fence.proxy.async.shared::cta;
    @receive mbarrier.arrive.expect_tx.shared::cta.b64 token, [bar], 64;
    barrier.cluster.arrive.aligned;
    barrier.cluster.wait.aligned;
{code}
{shifts}
    {policy}
    @send {op}
    @!receive bra ready;
wait:
    mbarrier.try_wait.parity.shared::cta.b64 done, [bar], 0;
    @!done bra wait;
ready:
    mad.wide.u32 out, rank, 64, out;
{store}
    barrier.cluster.arrive.aligned;
    barrier.cluster.wait.aligned;
    ret;
}}
"""


def input_buffer(arena, rank, im2col):
    # Independent uint32 CPU reference, with nonzero offsets on every
    # additional spatial axis and the final batch dimension.
    shape = [16, 8, 3, 3][:rank - 1] + [2] if im2col else [32] + [2] * (rank - 1)
    values = [1001 + 7 * i for i in range(prod(shape))]
    source = arena.buffer(struct.pack(f"<{len(values)}I", *values))
    if rank == 0:
        return source.offset, values[:16]
    desc = ctypes.create_string_buffer(128)
    strides = [4 * prod(shape[:i]) for i in range(1, rank)]
    if im2col:
        status = cuTensorMapEncodeIm2col(desc, 2, rank, source.offset, shape, strides,
                                         [0] * (rank - 2), [0] * (rank - 2), 4, 4, [1] * rank)
        start = sum(n * step for n, step in zip([1, 2, 1][:rank - 2] + [1], strides, strict=True)) // 4
        expected = [values[start + i * 16 + j] for i in range(4) for j in range(4)]
    else:
        status = cuTensorMapEncodeTiled(desc, 2, rank, source.offset, shape, strides,
                                       [16] + [1] * (rank - 1), [1] * rank)
        start = 4 + sum(strides) // 4
        expected = values[start:start + 16]
    if status:
        raise RuntimeError(f"tensor map rejected for {name(rank, im2col)}")
    return arena.buffer(desc.raw).offset, expected


def fixture(cubin, arch, case, cluster, mask, issuer, directory):
    arena = Arena()
    source, expected = input_buffer(arena, *case)
    output = b"".join(struct.pack("<16I", *(expected if mask & (1 << rank)
                                           else [0x70000000 + rank] * 16))
                      for rank in range(cluster))
    dest = arena.buffer(b"\xcc" * len(output), output)
    args = struct.pack("<QQII", source, dest.offset, mask, issuer)
    # Exercise rank-to-CTA translation along Y and Z as well.
    grid = {4: (2, 2, 1), 8: (2, 2, 2), 16: (4, 2, 2)}.get(cluster, (cluster, 1, 1))
    launch = Launch(arch, name(*case), grid, (1, 1, 1), grid, 0, args.hex(),
                    arena.segments, len(arena.before))
    launch.save(directory, cubin.read_bytes(), arena)


def compile_cases(root, arch, ptxas, pic, hint):
    kind = "hint" if hint else "pic" if pic else "abs"
    source = root / f"sm{arch}_{kind}.ptx"
    cubin = source.with_suffix(".cubin")
    header = f".version 8.8\n.target sm_{arch}a\n.address_size 64\n"
    source.write_text(header + "".join(entry(*case, hint) for case in CASES))
    args = [ptxas, f"-arch=sm_{arch}a", f"-pic={str(pic).lower()}", source, "-o", cubin]
    result = subprocess.run(args, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return cubin


def check(cli, directory, modes, error=None):
    for mode in modes:
        extra = ["--instruction-limit=10000", "--race"]
        if mode == "mechanism":
            extra += ["--hazards=trap"]
        try:
            report = replay(cli, directory, mode, extra)
        except RuntimeError as exc:
            if error and error in str(exc):
                continue
            raise RuntimeError(f"{directory.name}, {mode}: {exc}") from exc
        if error:
            raise AssertionError(f"{directory.name}, {mode}: missing {error}")
        if report.get("races") or report.get("mechanism", {}).get("hazards"):
            raise AssertionError((directory.name, mode, report.get("races"),
                                  report.get("mechanism", {}).get("hazards")))


def run(args, root, arch, pic=True, hint=False):
    cubin = compile_cases(root, arch, args.ptxas, pic, hint)
    # (cluster size, recipient mask, issuing rank). The second mask can
    # include the issuer. A remote-only issue and holes must leave all
    # unselected sentinels untouched. The singleton checks the CUDA
    # runtime branch bypassing the helper on SM120.
    probes = [(1, 1, 0), (2, 3, 0), (2, 1, 1), (4, 5, 2), (8, 129, 7)]
    if arch != 120:
        probes.append((16, 0x8001, 15))
    if hint:
        probes = [(4, 5, 2)]
    for case in CASES:
        for cluster, mask, issuer in probes:
            path = root / f"{cubin.stem}_{name(*case)}_{cluster}_{mask}_{issuer}"
            fixture(cubin, arch, case, cluster, mask, issuer, path)
            check(args.cli, path, args.mode)

    # Do not keep deliberately invalid launches under the replay corpus.
    negative = [(2, 0, "nonempty cluster mask"), (2, 5, "rank outside cluster")]
    if arch == 120:
        negative.append((9, 3, "exceeds the sm120 cap"))
    with tempfile.TemporaryDirectory() as tmp:
        for case in [CASES[0], CASES[-1]]:
            for cluster, mask, error in negative:
                path = Path(tmp) / f"{cubin.stem}_{name(*case)}_{cluster}_{mask}"
                fixture(cubin, arch, case, cluster, mask, 0, path)
                check(args.cli, path, args.mode, error)
    return len(CASES) * len(probes), 2 * len(negative)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--ptxas", default="ptxas")
    parser.add_argument("--mode", choices=["precise", "fast", "mechanism"], action="append")
    parser.add_argument("--keep", type=Path, help="save replayable positive cases and compiler inputs")
    args = parser.parse_args()
    args.mode = args.mode or ["precise", "fast", "mechanism"]
    with tempfile.TemporaryDirectory() as tmp:
        root = args.keep or Path(tmp)
        root.mkdir(parents=True, exist_ok=True)
        for arch, pic, hint in [(90, True, False), (100, True, False), (120, True, False),
                                (120, False, False), (120, True, True)]:
            passed, rejected = run(args, root, arch, pic, hint)
            print(f"sm{arch} pic={pic} hint={hint} {passed} transfers and {rejected} rejection "
                  f"cases passed in {len(args.mode)} modes")


if __name__ == "__main__":
    main()
