"""Build a local, single-file trainctl diagnostic from a fixed set of positive controls.

No diagnostic is submitted by this module. All GPU launches run once. See
semu/docs/H800.md for device constraints, evidence and the deferred probes.
"""
import argparse
import base64
from dataclasses import asdict
import json
import lzma
import os
from pathlib import Path
import re
import subprocess
import tempfile

from semu.tools.b200 import driver
from semu.tools.h800 import worker
from semu.tools.triton_replay import Launch, execute_image

ROOT = Path(__file__).resolve().parents[3]


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def payload(cases, blobs):
    data = bytearray()
    locations = {}
    for case in cases:
        for key in (case["code"], case["initial"]):
            if key not in locations:
                locations[key] = (len(data), len(blobs[key]))
                data.extend(blobs[key])
    return encode([cases, locations]) + b"\n" + data


def package(cases, blobs, ordinal):
    raw = payload(cases, blobs)
    packed = base64.b64encode(lzma.compress(raw, preset=3))
    batch = worker.digest(raw)
    source = "\n".join([Path(driver.__file__).read_text(), Path(worker.__file__).read_text(),
                        'if __name__ == "__main__":',
                        f'    run_batch(Driver({ordinal}), {packed!r}, "{batch}")', ""]).encode()
    return source, batch


class Builder:
    def __init__(self, cli, directory, match=""):
        self.cli = cli
        self.root = directory
        self.match = re.compile(match)
        self.cases = {}
        self.blobs = {}

    def add(self, name, launch, code, before, reference, *, ptrs=(0,), shared=0, **meta):
        if not self.match.search(name):
            return
        if (name in self.cases or len(name) > 120 or Path(name).is_absolute()
                or ".." in Path(name).parts):
            raise ValueError(name)
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True)
        case = dict(id=name, launch=asdict(launch), ptrs=ptrs, shared=shared, meta=meta,
                    code=worker.digest(code), initial=worker.digest(before))
        worker.validate_launch(case, code, before)
        self.blobs[case["code"]] = code
        self.blobs[case["initial"]] = before
        cubin = path / "kernel.cubin"
        cubin.write_bytes(code)
        (path / "initial.bin").write_bytes(before)
        (path / "launch.json").write_bytes(encode(case["launch"]))
        # An independent reference is mandatory except for explicitly marked
        # explorations of numerical behavior. No hazard or race is permitted.
        if reference is None and meta.get("origin") != "semu":
            raise ValueError(name + ": missing reference")
        for mode in ("precise", "mechanism", "fast"):
            extra = ["--instruction-limit=250000"]
            if mode == "mechanism":
                extra.append("--hazards=trap")
            try:
                with execute_image(self.cli, launch, cubin, before, mode, extra, 30) as (im, report):
                    actual = bytes(im)
            except RuntimeError as exc:
                raise RuntimeError(f"{name} failed {mode} preflight") from exc
            if report.get("races"):
                raise AssertionError(name + " has a race")
            worker.check_guards(case, before, actual)
            if reference is None:
                reference = actual
            if mode == "fast":
                case["fast"] = worker.digest(actual)
            elif actual != reference:
                offset = next(i for i, (a, b) in enumerate(zip(actual, reference)) if a != b)
                raise AssertionError(f"{name} {mode} differs at {offset}")
        case["reference"] = worker.digest(reference)
        (path / "expected.bin").write_bytes(reference)
        self.cases[name] = case

    def saved(self, name, directory, **kwargs):
        self.add(name, Launch.load(directory), (directory / "kernel.cubin").read_bytes(),
                 (directory / "initial.bin").read_bytes(), (directory / "expected.bin").read_bytes(),
                 **kwargs)

    def write(self, device):
        remaining = list(self.cases.values())
        if not remaining:
            raise ValueError("no samples")
        parts = []
        while remaining:
            n = min(worker.MAX_LAUNCHES, len(remaining))
            while n:
                source, batch = package(remaining[:n], self.blobs, device)
                if len(source) <= worker.SOURCE_LIMIT:
                    break
                n //= 2
            if not n:
                raise ValueError(f"{remaining[0]['id']} exceeds trainctl source limit")
            filename = f"diagnostic-{len(parts):02d}.py"
            path = self.root / filename
            path.write_bytes(source)
            compile(source, filename, "exec")
            parts.append(dict(script=filename, source=worker.digest(source), batch=batch,
                              ids=[case["id"] for case in remaining[:n]]))
            del remaining[:n]
            print(filename, n, "launches,", len(source), "bytes", flush=True)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        manifest = dict(revision=revision, device=device, parts=parts, cases=self.cases)
        (self.root / "manifest.json").write_bytes(encode(manifest))


def main():
    from .workloads import GENERATORS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--device", type=int, required=True, choices=range(4))
    parser.add_argument("--suite", required=True, action="append", choices=sorted(GENERATORS))
    parser.add_argument("--match", default="", help="select control IDs by regular expression")
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build-rel/cli/semu")
    parser.add_argument("--ptxas", default="ptxas")
    parser.add_argument("--nvrtc", default="libnvrtc.so.12")
    args = parser.parse_args()
    os.environ.update(CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    args.out.mkdir(exist_ok=False, parents=True)
    builder = Builder(args.cli, args.out, args.match)
    with tempfile.TemporaryDirectory() as tmp:
        for suite in args.suite:
            path = Path(tmp) / suite
            path.mkdir()
            GENERATORS[suite](builder, path, args)
    builder.write(args.device)


if __name__ == "__main__":
    main()
