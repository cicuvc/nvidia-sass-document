#!/usr/bin/env python3
"""Replay measured H100 FP16/BF16 results without GPU or network access.

Compile matching SM90 Triton kernels. Only the output arrays and input hashes
are kept in the repository. The --record command takes an existing directory
from h100_smoke.py and writes a new archive without using a device.
"""

import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Launch, replay  # noqa: E402

REFERENCE = ROOT / "semu/tests/data/h100_random.npz"


def prepare_samples(out, arch=90):
    from semu.tools.triton_check import workloads, compile_case

    selected = {"scan", "divide_i64", "dot_fp16_64", "dot_bf16_128x64x32", "dot_fp16_tn_64x64x32"}
    rng = np.random.default_rng(8102)
    for case in workloads():
        name = case[0]
        if name not in selected:
            continue
        path = out / name
        abi = compile_case(case, arch, path)
        desc = Launch.load(path)
        image = bytearray((path / "initial.bin").read_bytes())
        if name.startswith("dot_"):
            # Small integral matrix fixtures are already checked against NumPy.
            # Randomize normal operands to also test internal accumulation.
            for offset, length in desc.segments[:2]:
                x = rng.standard_normal(length // 2).astype(np.float32)
                values = ((x.view(np.uint32) >> 16).astype(np.uint16)
                          if "bf16" in name else x.astype(np.float16))
                image[offset:offset + length] = values.tobytes()
            (path / "initial.bin").write_bytes(image)
            desc = replace(desc, fast_fp32=(2,))
            (path / "launch.json").write_text(json.dumps(asdict(desc), indent=2) + "\n")
            # The generated matrix reference uses integral inputs. Replace it
            # with the appropriate H100 results before any CPU comparisons.
        data = bytes.fromhex(desc.params)
        params = [(p.kind == "pointer", data[p.offset:p.offset + p.size]) for p in abi.params]
        yield path, ((path / "kernel.cubin").read_bytes(), desc.kernel, desc.grid, desc.block,
                     abi.shared, params, bytes(image))


def input_digest(image, launch):
    contents = b"".join(image[off:off + n] for off, n in launch.segments[:2])
    return sha256(contents).hexdigest()


def record(directory, archive):
    if archive.exists():
        raise ValueError(f"refusing to replace existing archive {archive}")
    values = {}
    for case in sorted(directory.glob("dot_*")):
        desc = Launch.load(case)
        initial = (case / "initial.bin").read_bytes()
        native = (case / "expected.bin").read_bytes()
        lo, n = desc.segments[2]
        if native[:lo] != initial[:lo] or native[lo+n:] != initial[lo+n:]:
            raise AssertionError(f"{case.name} changed an input or guard")
        values[case.name] = np.frombuffer(native, "<u4", count=n//4, offset=lo)
        values[case.name + "_sha256"] = input_digest(initial, desc)
    if len(values) != 6:
        raise ValueError("expected three measured H100 matrices")
    np.savez_compressed(archive, **values)


def check(cli, out, archive):
    for case, _ in prepare_samples(out):
        if case.name.startswith("dot_"):
            desc = Launch.load(case)
            data = bytearray((case / "initial.bin").read_bytes())
            if input_digest(data, desc) != archive[case.name + "_sha256"].item():
                raise AssertionError(f"{case.name} inputs differ from H100 reference")
            lo, n = desc.segments[2]
            values = archive[case.name].tobytes()
            if len(values) != n:
                raise AssertionError("incorrect H100 output length")
            data[lo:lo+n] = values
            (case / "expected.bin").write_bytes(data)
        for mode in ("precise", "mechanism", "fast"):
            report = replay(cli, case, mode)
            error = report.get("fp32_comparison", {}).get("max_absolute_error", 0)
            print(f"{case.name} {mode} passed max_abs={error:.7g}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--record", type=Path, help="existing H100 sample directory")
    parser.add_argument("--archive", type=Path, default=REFERENCE)
    args = parser.parse_args()
    if args.record:
        record(args.record, args.archive)
        return
    with tempfile.TemporaryDirectory() as tmp, np.load(args.archive, allow_pickle=False) as archive:
        check(args.cli, Path(tmp), archive)


if __name__ == "__main__":
    main()
