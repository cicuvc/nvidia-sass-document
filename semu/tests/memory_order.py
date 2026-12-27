#!/usr/bin/env python3
"""Assemble PTX flag exchanges offline and verify SASS ordering on the CPU."""
import argparse
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


# CTA 1 publishes and CTA 0 polls. Sorting the events by CTA would invert
# communication. The CTA-scope variant uses two warps of one block instead.
CASES = {
    "device": ("gpu", "release", "acquire"),
    "system": ("sys", "release", "acquire"),
    "block": ("cta", "release", "acquire"),
    "fences": ("gpu", "fence", "fence"),
    "atomic": ("gpu", "atom_release", "atom_acquire"),
    "missing_release": ("gpu", "relaxed", "acquire"),
    "missing_acquire": ("gpu", "release", "relaxed"),
    "relaxed_rmw": ("gpu", "atom_relaxed", "atom_relaxed"),
    # At CTA scope the ISETP on the poll path waits for the local flag's
    # scoreboard even without an explicit acquire NOP in these binaries.
    "local_poll": ("cta", "release", "relaxed"),
    "shared_flag": ("shared", "release", "acquire"),
    "shared_poll": ("shared", "release", "relaxed"),
    "early_fence": ("shared", "early", "acquire"),
}


# A Gluon warp dispatcher broadcasts the same role word by letting all
# lanes write one shared location. A subsequent barrier protects readers
# but cannot retroactively order the writes. A single writer is the control.
def role_word(name, one_writer):
    return f"""
.visible .entry {name}(.param .u64 buffer) {{
    .shared .align 4 .u32 role;
    .reg .u32 tid, value;
    .reg .u64 p;
    .reg .pred leader;
    ld.param.u64 p, [buffer];
    mov.u32 tid, %tid.x;
    setp.eq.u32 leader, tid, 0;
    mov.u32 value, 0x01000202;
    {"@leader " if one_writer else ""}st.shared.u32 [role], value;
    bar.sync 0;
    ld.shared.u32 value, [role];
    mad.wide.u32 p, tid, 4, p;
    st.global.u32 [p], value;
    ret;
}}
"""


# Only lane zero in the consumer CTA acquires the publisher's clock.
# Its first 16-lane group receives it through WARPSYNC. Lane 16 belongs
# to another group at the same PC and races with the second store.
RELAY = """
.visible .entry relay(.param .u64 buffer) {
    .reg .pred pred;
    .reg .u32 lane, id, value, one, flag, members, x, y;
    .reg .u64 p;
    ld.param.u64 p, [buffer];
    mov.u32 lane, %laneid;
    mov.u32 id, %ctaid.x;
    setp.eq.u32 pred, id, 0;
    @pred bra observer;
    setp.ne.u32 pred, lane, 0;
    @pred ret;
    mov.u32 value, 42;
    mov.u32 one, 1;
    st.global.u32 [p], value;
    st.global.u32 [p+4], value;
    st.release.gpu.global.u32 [p+8], one;
    ret;
observer:
    setp.ne.u32 pred, lane, 0;
    @pred bra arrive;
poll:
    ld.acquire.gpu.global.u32 flag, [p+8];
    setp.eq.u32 pred, flag, 0;
    @pred bra poll;
arrive:
    setp.lt.u32 pred, lane, 16;
    selp.b32 members, 0x0000ffff, 0xffff0000, pred;
    bar.warp.sync members;
    setp.eq.u32 pred, lane, 1;
    @pred ld.global.u32 x, [p];
    @pred st.global.u32 [p+12], x;
    setp.eq.u32 pred, lane, 16;
    @pred ld.global.u32 y, [p+4];
    @pred st.global.u32 [p+16], y;
    ret;
}
"""


def copy_groups(name, early):
    return f"""
.visible .entry {name}(.param .u64 input, .param .u64 output) {{
    .shared .align 16 .b8 tile[256];
    .reg .u32 lane, off, peer, dst, src, x, y;
    .reg .u64 a, b, delta;
    ld.param.u64 a, [input];
    ld.param.u64 b, [output];
    mov.u32 lane, %laneid;
    mov.u32 dst, tile;
    shl.b32 off, lane, 2;
    add.u32 dst, dst, off;
    cvt.u64.u32 delta, off;
    add.u64 a, a, delta;
    add.u64 b, b, delta;
    xor.b32 peer, lane, 16;
    shl.b32 peer, peer, 2;
    mov.u32 src, tile;
    add.u32 src, src, peer;
    cp.async.ca.shared.global [dst], [a], 4;
    cp.async.commit_group;
    cp.async.ca.shared.global [dst+128], [a+128], 4;
    cp.async.commit_group;
    cp.async.wait_group 1;
    bar.warp.sync 0xffffffff;
    ld.shared.u32 x, [src];
    {"ld.volatile.shared.u32 y, [src+128];" if early else ""}
    cp.async.wait_group 0;
    bar.warp.sync 0xffffffff;
    {"" if early else "ld.shared.u32 y, [src+128];"}
    st.global.u32 [b], x;
    st.global.u32 [b+128], y;
    ret;
}}
"""


def phase_poll(arrive, wait):
    # ptxas 13.1 emits identical SYNCS and scheduling words for all four
    # combinations on each target. Test the machine-level observation.
    return f"""
.visible .entry phase_{arrive}_{wait}(.param .u64 buffer) {{
    .shared .align 8 .b64 barrier;
    .shared .align 4 .u32 data;
    .reg .b32 tid, addr, src, value;
    .reg .b64 token, p;
    .reg .pred pred;
    ld.param.u64 p, [buffer];
    mov.u32 tid, %tid.x;
    setp.eq.u32 pred, tid, 0;
    mov.u32 addr, barrier;
    @pred mbarrier.init.shared::cta.b64 [addr], 1;
    mov.u32 src, data;
    bar.sync 0;
    @!pred bra poll;
    mov.u32 value, 73;
    st.shared.u32 [src], value;
    mbarrier.arrive.{arrive}.cta.shared::cta.b64 token, [addr];
poll:
    mbarrier.try_wait.parity.{wait}.cta.shared::cta.b64 pred, [addr], 0;
    @!pred bra poll;
    ld.shared.u32 value, [src];
    mad.wide.u32 p, tid, 4, p;
    st.global.u32 [p], value;
    ret;
}}
"""


def exchange(name, scope, producer, consumer):
    shared = scope == "shared"
    if shared:
        scope = "cta"
    init = """
    setp.eq.u32 pred, tid, 0;
    @pred st.shared.u32 [mailbox], 0;
    bar.sync 0;""" if shared else ""
    actor = "shr.u32 id, tid, 5;" if scope == "cta" else "mov.u32 id, %ctaid.x;"
    fence = f"fence.acq_rel.{scope};"
    if shared:
        order = "relaxed" if producer == "early" else producer
        store = f"st.{order}.cta.shared.u32 [mailbox], one;"
    elif producer.startswith("atom_"):
        store = f"atom.{producer[5:]}.{scope}.global.exch.b32 old, [p+4], one;"
    elif producer == "fence":
        store = f"{fence} st.relaxed.{scope}.global.u32 [p+4], one;"
    else:
        store = f"st.{producer}.{scope}.global.u32 [p+4], one;"
    if shared:
        load = f"ld.{consumer}.cta.shared.u32 flag, [mailbox];"
    elif consumer.startswith("atom_"):
        load = f"atom.{consumer[5:]}.{scope}.global.add.u32 flag, [p+4], 0;"
    else:
        order = "relaxed" if consumer == "fence" else consumer
        load = f"ld.{order}.{scope}.global.u32 flag, [p+4];"
    return f"""
.visible .entry {name}(.param .u64 buffer) {{
    {".shared .align 4 .u32 mailbox;" if shared else ""}
    .reg .u32 tid, lane, id, value, one, old, flag;
    .reg .u64 p, payload;
    .reg .pred pred;
    ld.param.u64 p, [buffer];
    mov.u32 tid, %tid.x;
    {init}
    and.b32 lane, tid, 31;
    setp.ne.u32 pred, lane, 0;
    @pred ret;
    {actor}
    setp.eq.u32 pred, id, 0;
    @pred bra poll;
    mov.u32 value, 42;
    mov.u32 one, 1;
    {fence if producer == "early" else ""}
    st.global.u32 [p], value;
    {store}
    ret;
poll:
    {load}
    setp.eq.u32 pred, flag, 0;
    @pred bra poll;
    {fence if consumer == "fence" else ""}
    // Keep the payload load after the poll even in the relaxed controls.
    sub.u32 flag, flag, 1;
    mul.wide.u32 payload, flag, 4;
    add.u64 payload, p, payload;
    ld.global.u32 value, [payload];
    st.global.u32 [p+8], value;
    ret;
}}
"""


def check(cli, root, blob, arch, name, case):
    scope, producer, consumer = case
    racy = (producer == "early" or producer.endswith("relaxed") or
            (scope == "gpu" and consumer.endswith("relaxed")))
    arena = Arena()
    # A same-value write gives a deterministic CPU reference for both
    # schedules of each intentionally unordered pair.
    initial = struct.pack("<III", 42 if racy else 0, 0, 0)
    ptr = arena.buffer(initial, struct.pack("<III", 42, int(scope != "shared"), 42)).offset
    grid, block = (1, 64) if scope in ("cta", "shared") else (2, 1)
    expected = [[ptr, ptr + 4]] if racy else []
    verify(cli, root, blob, arch, name, arena, grid, block, (ptr,), expected)


def verify(cli, root, blob, arch, name, arena, grid, block, params, expected, cluster=1):
    args = struct.pack(f"<{len(params)}Q", *params)
    launch = Launch(arch, name, (grid, 1, 1), (block, 1, 1), (cluster, 1, 1), 0,
                    args.hex(), arena.segments, len(arena.before))
    launch.save(root, blob, arena)
    for mode in ("precise", "fast", "mechanism"):
        workers = 1 if name == "relaxed_rmw" else 2
        extra = [f"--workers={workers}", "--race", "--instruction-limit=25000"]
        if mode == "mechanism" and name not in ("early", "peer_early"):
            extra.append("--hazards=trap")
        report = replay(cli, root, mode, extra)
        overlaps = sorted(r["overlap"] for r in report["races"])
        if overlaps != expected:
            raise AssertionError(f"sm{arch} {name} {mode} expected {expected}, got {overlaps}")
        if name == "same_word" and any(r["a_insn"] != "STS" or r["b_insn"] != "STS"
                                       for r in report["races"]):
            raise AssertionError(f"sm{arch} {mode} expected only shared write conflicts")


def check_warp(cli, root, blob, arch):
    arena = Arena()
    ptr = arena.buffer(struct.pack("<5I", 0, 42, 0, 0, 0), struct.pack("<5I", 42, 42, 1, 42, 42)).offset
    verify(cli, root, blob, arch, "relay", arena, 2, 32, (ptr,), [[ptr + 4, ptr + 8]])
    for name, count in (("single_writer", 0), ("same_word", 127)):
        arena = Arena()
        ptr = arena.buffer(bytes(512), struct.pack("<I", 0x01000202) * 128).offset
        verify(cli, root, blob, arch, name, arena, 1, 128, (ptr,), [[0x400, 0x404]] * count)
    for name in ("both", "early"):
        # The early read may see the old bytes or the new ones. Both are
        # zero, so this control checks the completion edge independently.
        values = list(range(1, 65))
        if name == "early":
            values[32:] = [0] * 32
        arena = Arena()
        src = arena.buffer(struct.pack("<64I", *values)).offset
        result = struct.pack("<64I", *(values[lane ^ 16] for lane in range(64)))
        dst = arena.buffer(bytes(256), result).offset
        # The kernel's tile follows the 0x400-byte shared prefix.
        expected = [[i, i + 4] for i in range(0x480, 0x500, 4)] if name == "early" else []
        verify(cli, root, blob, arch, name, arena, 1, 32, (src, dst), expected)


def peer_copy(name, early):
    # One thread per CTA. Each sender copies two 16-byte chunks to the other
    # rank, which signals only the receiver's mbarrier. An optional volatile
    # pre-wait read races without affecting the final checked output.
    return f"""
.visible .entry {name}(.param .u64 buffer)
.explicitcluster
.reqnctapercluster 2
{{
    .shared .align 16 .b8 tile[80];
    .reg .b32 src, dst, bar, rank, peer, target, signal, i, val;
    .reg .b64 ptr, token;
    .reg .pred pred;
    ld.param.u64 ptr, [buffer];
    mov.u32 rank, %cluster_ctarank;
    xor.b32 peer, rank, 1;
    mov.u32 src, tile;
    add.u32 dst, src, 32;
    add.u32 bar, src, 64;
    mbarrier.init.shared::cta.b64 [bar], 1;
    fence.mbarrier_init.release.cluster;
    mbarrier.arrive.expect_tx.shared::cta.b64 token, [bar], 32;
    mad.lo.u32 val, rank, 16, 7;
    st.shared.v4.u32 [src], {{val, val, val, val}};
    add.u32 val, val, 1;
    st.shared.v4.u32 [src+16], {{val, val, val, val}};
    fence.proxy.async.shared::cta;
    barrier.cluster.arrive.aligned;
    barrier.cluster.wait.aligned;
    mapa.shared::cluster.u32 target, dst, peer;
    mapa.shared::cluster.u32 signal, bar, peer;
    cp.async.bulk.shared::cluster.shared::cta.mbarrier::complete_tx::bytes
        [target], [src], 32, [signal];
    {"ld.volatile.shared.u32 i, [dst];" if early else ""}
poll:
    mbarrier.try_wait.parity.shared::cta.b64 pred, [bar], 0;
    @!pred bra poll;
    mad.wide.u32 ptr, rank, 32, ptr;
    mov.u32 i, 0;
store:
    ld.shared.u32 val, [dst];
    st.global.u32 [ptr], val;
    add.u32 dst, dst, 4;
    add.u64 ptr, ptr, 4;
    add.u32 i, i, 1;
    setp.lt.u32 pred, i, 8;
    @pred bra store;
    barrier.cluster.arrive.aligned;
    barrier.cluster.wait.aligned;
    ret;
}}
"""


def check_peer_copy(cli, root, blob, arch):
    output = struct.pack("<16I", *[7 + 16 * (rank ^ 1) + (i // 4)
                                  for rank in (0, 1) for i in range(8)])
    for name in ("peer_copy", "peer_early"):
        arena = Arena()
        ptr = arena.buffer(bytes(64), output).offset
        races = [[0x420, 0x424]] * 2 if name == "peer_early" else []
        verify(cli, root, blob, arch, name, arena, 2, 1, (ptr,), races, cluster=2)


def multicast(name, release, acquire):
    # Both CTAs initially touch the same local offset. CTA 0 then multicasts
    # over it in both blocks. Only the remote reuse needs a cluster handoff.
    before = "fence.proxy.async::generic.release.sync_restrict::shared::cta.cluster;"
    after = "fence.proxy.async::generic.acquire.sync_restrict::shared::cluster.cluster;"
    return f"""
.visible .entry {name}(.param .u64 buffer)
.explicitcluster
.reqnctapercluster 2
{{
    .shared .align 16 .b8 tile[16];
    .shared .align 8 .b64 state;
    .reg .b32 addr, val, buf, rank;
    .reg .b16 mask;
    .reg .b64 ptr, token;
    .reg .pred pred;
    ld.param.u64 ptr, [buffer];
    mov.u32 rank, %cluster_ctarank;
    mov.u32 addr, state;
    mov.u32 buf, tile;
    st.shared.u32 [buf], rank;
    bar.sync 0;
    ld.shared.u32 val, [buf];
    bar.sync 0;
    mbarrier.init.shared::cta.b64 [addr], 1;
    fence.mbarrier_init.release.cluster;
    {before if release else ""}
    barrier.cluster.arrive.relaxed.aligned;
    barrier.cluster.wait.aligned;
    {after if acquire else ""}
    mbarrier.arrive.expect_tx.shared::cta.b64 token, [addr], 16;
    mov.u16 mask, 3;
    setp.eq.u32 pred, val, 0;
    @pred cp.async.bulk.shared::cluster.global.mbarrier::complete_tx::bytes.multicast::cluster
        [buf], [ptr], 16, [addr], mask;
poll:
    mbarrier.try_wait.parity.shared::cta.b64 pred, [addr], 0;
    @!pred bra poll;
    ld.shared.u32 val, [buf];
    mad.wide.u32 ptr, rank, 4, ptr;
    st.global.u32 [ptr+16], val;
    ret;
}}
"""


def check_multicast(args, root, arch):
    # CUDA 13.1 emits the same cluster wait with and without the restricted
    # acquire. Keep all four PTX inputs to detect a change in that lowering.
    probes = [(f"multicast_{r}_{a}", r, a) for r in range(2) for a in range(2)]
    source = root / "multicast.ptx"
    binary = root / "multicast.cubin"
    header = f".version 8.8\n.target sm_{arch}a\n.address_size 64\n"
    source.write_text(header + "".join(multicast(*probe) for probe in probes))
    subprocess.run([args.ptxas, f"-arch=sm_{arch}a", str(source), "-o", str(binary)], check=True)
    blob = binary.read_bytes()
    for name, release, _ in probes:
        arena = Arena()
        ptr = arena.buffer(struct.pack("<6I", 33, 0, 0, 0, 0, 0),
                           struct.pack("<6I", 33, 0, 0, 0, 33, 33)).offset
        expected = [] if release else [[0x400, 0x404]]
        verify(args.cli, root, blob, arch, name, arena, 2, 1, (ptr,), expected, cluster=2)
    print(f"sm{arch} passed {len(probes)} multicast cases in three modes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--ptxas", default="ptxas")
    args = parser.parse_args()
    body = "".join(exchange(name, *case) for name, case in CASES.items())
    body += RELAY + copy_groups("both", False) + copy_groups("early", True)
    body += role_word("single_writer", True) + role_word("same_word", False)
    body += peer_copy("peer_copy", False) + peer_copy("peer_early", True)
    phases = [(a, b) for a in ("release", "relaxed") for b in ("acquire", "relaxed")]
    body += "".join(phase_poll(*pair) for pair in phases)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "order.ptx"
        binary = root / "order.cubin"
        for arch in (90, 100, 120):
            header = f".version 8.8\n.target sm_{arch}\n.address_size 64\n"
            source.write_text(header + body)
            subprocess.run([args.ptxas, f"-arch=sm_{arch}", str(source), "-o", str(binary)],
                           check=True)
            blob = binary.read_bytes()
            for name, case in CASES.items():
                check(args.cli, root, blob, arch, name, case)
            check_warp(args.cli, root, blob, arch)
            for arrive, wait in phases:
                arena = Arena()
                ptr = arena.buffer(bytes(256), struct.pack("<I", 73) * 64).offset
                verify(args.cli, root, blob, arch, f"phase_{arrive}_{wait}", arena,
                       1, 64, (ptr,), [])
            check_peer_copy(args.cli, root, blob, arch)
            print(f"sm{arch} passed {len(CASES)} flag exchanges, 5 warp, 2 peer copy and "
                  f"{len(phases)} phase cases in three modes")
            if arch in (90, 100):
                check_multicast(args, root, arch)


if __name__ == "__main__":
    main()
