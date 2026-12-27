#!/usr/bin/env python3
"""Replay the GB202 uniform-register probes offline with simulated clocks.

The timed blocks come from the hardware probes. The default LDG prologue
also keeps the original single-clock req and reports its potential hazards.
--protect-setup adds one clock to that preamble, before the CTA barrier.
No CUDA runtime or device is used.
"""

import argparse
from pathlib import Path
import struct
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/asm_construct"))
from assembler import assemble  # noqa: E402
from probe_udp_urf import source as udp  # noqa: E402
from probe_urf_cross_pipe import FAMILIES, source as cross  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, execute  # noqa: E402


def measure(cli, root, program, participants=None):
    arena = Arena()
    if participants is None:
        name, warps, participants = "_Z8urfcross", 8, (0,)
        output = arena.buffer(bytes(16)).offset
        params = struct.pack("<QQ", output, arena.buffer(bytes(1024)).offset)
    else:
        name, warps = "_Z8udpprobe", max(participants) + 1
        output = arena.buffer(bytes(16 * warps)).offset
        params = struct.pack("<Q", output)

    cubin = assemble(program, arch="sm120", check_deps=True)
    launch = Launch(120, name, (1, 1, 1), (warps * 32, 1, 1), (1, 1, 1),
                    4096, params.hex(), arena.segments, len(arena.before))
    launch.save(root, cubin, arena, reference=False)
    data, result = execute(cli, launch, root / "kernel.cubin", root / "initial.bin",
                           "mechanism", ["--workers=1", "--hazards=report"])
    clocks = [struct.unpack_from("<QQ", data, output + 16 * warp) for warp in participants]
    if any(start >= end for start, end in clocks):
        raise RuntimeError(f"missing or invalid simulated clock pair in {clocks}")
    # The hardware UDP probe divides aggregate work by the longest
    # per-warp interval. Participants branch into the body at different PCs.
    elapsed = max(end - start for start, end in clocks)
    return elapsed, result["mechanism"]["hazard_count"]


def samples(n, families, protect_setup):
    for op, sources in (("ulop3", (8, 9, 10)), ("ulop3", (8, 10, 12)), ("ulop3", (8, 12, 16)),
                        ("uimad_wide", (8, 9, 10)), ("uimad_wide", (8, 13, 18))):
        rows = len({s >> 2 for s in sources})
        yield op, rows, "solo", udp(op, n, (0,), sources, "fixed", "alt", 0), (0,)
    for actors in ((0,), (0, 4), (0, 1)):
        body = udp("ulop3", n, actors, (8, 9, 10), "fixed", "alt", 1)
        yield "ulop3_eg", 1, "+".join(map(str, actors)), body, actors

    for rows in (1, 3):
        yield "ulop3_eg", rows, "solo", cross("int", "solo", n, 1, rows), None
        for family in families:
            for placement in ("same_gpr", "same_ur", "same_pred", "diff_ur"):
                body = cross(family, placement, n, 1, rows)
                if family == "ldg" and protect_setup:
                    setup = "LDCU.64 {UR20,UR21}, #spec_const(SLOT_DEFAULT_CDESC);"
                    if body.count(setup + "[3:7:{}:1:0]") != 1:
                        raise RuntimeError("unexpected LDG probe prologue")
                    body = body.replace(setup + "[3:7:{}:1:0]", setup + "[3:7:{}:2:0]")
                yield family, rows, placement, body, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--count", type=int, default=128)
    parser.add_argument("--family", nargs="+", choices=FAMILIES, default=FAMILIES)
    parser.add_argument("--protect-setup", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.count <= 256:
        parser.error("--count must be in 1..256 to fit the measured unrolled region")
    with tempfile.TemporaryDirectory(prefix="semu-urf-") as directory:
        print("operation rows placement clocks clocks/op inst/clock hazards")
        for op, rows, placement, source, warps in samples(args.count, args.family, args.protect_setup):
            span, hazards = measure(args.cli, Path(directory), source, warps)
            ops = args.count * (len(warps) if warps else 1)
            print(op, rows, placement, span, f"{span / args.count:.3f}",
                  f"{ops / span:.3f}", hazards, flush=True)


if __name__ == "__main__":
    main()
