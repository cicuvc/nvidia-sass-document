"""Offline B200 measurements for paired CTA MXFP8 scale selection."""
import argparse
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tests.nvcc_matrix import Probe  # noqa: E402
from semu.tests.tcgen05_cases import kinds  # noqa: E402
from semu.tools.b200.archive import sha  # noqa: E402
from semu.tools.b200.evidence import load  # noqa: E402
from semu.tools.triton_replay import replay  # noqa: E402

DATA = ROOT / "notes/sm100/data/b200"


def original(probe, rows, capture):
    # The original producer wrote only the local B shard to every
    # partition, leaving the second scale word zero for M256.
    a, b, meta, sa, sb, desc = probe.inputs
    old = np.zeros_like(sb[:, 0])
    if rows == 64:
        old[:] = sb[0, ::2]
    else:
        old[:, :, 0] = sb[0, 0, :, :2].T
    result = np.frombuffer(bytes.fromhex(capture["data"]), dtype="<f4")
    return replace(probe, inputs=(a, b, meta, sa[:, 0], old, desc), expected=result)


def expand(probe):
    # The new kernel accepts separate blocks for every partition. Broadcast
    # the original inputs to preserve the TMEM image of the failing kernel.
    a, b, meta, sa, sb, desc = probe.inputs
    copies = tuple(x[:, None].repeat(4, axis=1) for x in (sa, sb))
    return replace(probe, inputs=(a, b, meta, *copies, desc))


def tagged(probe, rows, n, axis):
    # With unit operands the unscaled result is exactly 32. Tag the
    # E8M0 exponents with the partition, lane or byte under test.
    a, b, meta, _, _, desc = probe.inputs
    a_one = 0x38 if probe.suffix.startswith("_e4m3") else 0x3c
    raw_a = np.full(a.nbytes, a_one, np.uint8)
    raw_b = np.full(b.nbytes * n // 64, 0x3c if a_one == 0x38 else 0x38, np.uint8)
    rank, row, col = np.indices((2, 128, n * rows // 128))
    exponent = np.zeros_like(row)
    sa = np.full((2, 4, 32, 4, 4), 127, np.uint8)
    sb = np.full_like(sa, 127)
    symbol = probe.symbol
    if n == 64:
        table = sa if axis.startswith("a-") else sb
        if axis.endswith("-rank"):
            table[:] = 127 + np.arange(8).reshape(2, 4, 1, 1, 1)
            exponent = 4 * rank + row // 32
        elif axis.endswith("-lane"):
            table[:] = 127 + np.arange(32).reshape(1, 1, 32, 1, 1)
            exponent = (row if table is sa else col) % 32
        elif axis.endswith("-byte"):
            table[:] = 127 + np.arange(16).reshape(1, 1, 1, 4, 4)
            exponent = (4 * (row % rows // 32) + (desc >> 29 & 3) if table is sa else
                        4 * (col // 32) + (desc >> 4 & 3))
    else:
        symbol += f"_n{n}"
        desc = (desc & ~(63 << 17)) | ((n // 8) << 17)
        # Two blocks of four words, including columns beyond N=128.
        owner, block, warp, lane, word = np.indices((2, 2, 4, 32, 4))
        tags = np.zeros_like(owner)
        if axis == "b-pos":
            tags = owner * 4 + warp + 8 * (lane // 4)
            exponent = rank * 4 + row // 32 + 8 * (col % 32 // 4)
        elif axis == "b-col":
            tags = 4 * block + word
            exponent = col // 32
        sb = (127 + tags).astype(np.uint8).repeat(4)
    result = np.ldexp(np.full(exponent.shape, 32, np.float32), exponent)
    return replace(probe, symbol=symbol, inputs=(raw_a, raw_b, meta, sa, sb, desc), expected=result)


def cases():
    first = load(DATA / "b200.jsonl.gz")
    mapping = load(DATA / "scale-map.jsonl.gz")
    follow = load(DATA / "scale-follow.jsonl.gz")
    for rows in (64, 128):
        for kernel, suffix, expected, inputs in kinds(2, rows, all_pairs=True):
            name = "pair/" + kernel + suffix
            if name not in first or not kernel.startswith("mx8_"):
                continue
            probe = Probe("tcgen05_kinds", kernel, 128, expected, inputs, suffix, cluster=2)
            yield name, original(probe, rows, first[name]), first[name], True
            yield name + "-64-ref", probe, follow.pop(name + "-64-ref"), False
            for axis in ("unit", "a-rank", "a-lane", "a-byte", "b-rank", "b-lane", "b-byte"):
                key = name + "-" + axis
                yield key, tagged(probe, rows, 64, axis), mapping.pop(key), False
            if suffix.startswith("_e4m3"):
                for n in (96, 128, 256):
                    for axis in ("unit", "b-pos", "b-col"):
                        key = f"{name}-{n}-{axis}"
                        yield key, tagged(probe, rows, n, axis), follow.pop(key), False
    if mapping or follow:
        raise AssertionError("unreplayed B200 scale measurements")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--nvcc", default="nvcc")
    parser.add_argument("--mode", action="append", choices=("precise", "mechanism", "fast"))
    args = parser.parse_args()
    count = runs = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        cubin = path / "kernel.cubin"
        src = Path(__file__).with_name("tcgen05_kinds.cu")
        subprocess.run([args.nvcc, "--cubin", "-std=c++20", "-O3", "-arch=sm_100a",
                        str(src), "-o", str(cubin)], check=True)
        blob = cubin.read_bytes()
        for key, probe, row, compact in cases():
            probe.save(path, blob, 100)
            if sha(probe.expected.tobytes()) != row["output"]:
                raise AssertionError(f"{key} reference differs from measured D")
            if sha((path / "initial.bin").read_bytes()) != row["initial"]:
                raise AssertionError(f"{key} input differs from device capture")
            ref = sha((path / "expected.bin").read_bytes())
            if row["images"] != [ref] * row["count"]:
                raise AssertionError(f"{key} a device trial differs from the reference")
            if compact:
                expand(probe).save(path, blob, 100)
            count += 1
            for mode in args.mode or ("precise",):
                try:
                    replay(args.cli, path, mode, extra=["--instruction-limit=250000"])
                except (AssertionError, RuntimeError) as error:
                    raise AssertionError(f"{key} {mode}") from error
                runs += 1
    if count != 81:
        raise AssertionError(f"incomplete scale coverage: {count}")
    print(f"B200 paired MXFP8: {count} configurations, {runs} CPU replays")


if __name__ == "__main__":
    main()
