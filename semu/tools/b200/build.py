"""Build the portable zipapp locally. No CUDA driver is used by the build."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from semu.tools.triton_replay import Launch, compare_fp32, execute_image
from .archive import Bundle, encode, sha, validate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ORDER = ("smoke", "state", "retention", "interlock", "issue", "service", "turnover",
         "scaled", "float", "triton", "controls", "split", "cluster", "tmem", "umma",
         "pair", "tma", "fault")


class Builder:
    def __init__(self, tmp, *, selected=None):
        self.tmp = tmp
        self.selected = selected
        self.data = {}
        self.cases = {}
        self.excluded = {}

    def wants(self, suite, name):
        return self.selected is None or suite + "/" + name in self.selected

    def store(self, value):
        if value is None:
            return None
        digest = sha(value)
        self.data.setdefault(digest, bytes(value))
        return digest

    def add(self, suite, name, desc, cubin, before, reference, *, kind="exact",
            repeats=3, ptrs=(0,), shared=0, **meta):
        ident = suite + "/" + name
        if not self.wants(suite, name):
            return
        if ident in self.cases or suite not in ORDER:
            raise ValueError(ident)
        case = dict(id=ident, suite=suite, launch=asdict(desc),
                    code=self.store(cubin), initial=self.store(before),
                    expected=self.store(reference), kind=kind, repeats=repeats,
                    ptrs=ptrs, shared=shared, meta=meta)
        validate(case, cubin, before, reference)
        self.cases[ident] = case

    def saved(self, suite, name, path, **kw):
        self.add(suite, name, Launch.load(path), (path / "kernel.cubin").read_bytes(),
                 (path / "initial.bin").read_bytes(), (path / "expected.bin").read_bytes(), **kw)

    def verify_cpu(self, cli, jobs, modes):
        def check(case):
            desc = Launch(**case["launch"])
            path = self.tmp / (case["code"] + ".cubin")
            before = self.data[case["initial"]]
            expected = self.data.get(case["expected"])
            for mode in modes:
                extra = ["--instruction-limit=250000"]
                if mode == "fast" and case["suite"] == "float":
                    extra.append("--fast-fallback=exceptional")
                with execute_image(cli, desc, path, before, mode, extra, 60) as (image, _):
                    actual = bytes(image)
                if mode == "fast" and case["suite"] == "scaled":
                    # Fast dot accumulation can round differently, especially
                    # near cancellation. Never relax the device comparison.
                    start, size = desc.segments[-1]
                    case["fast_different_bytes"] = sum(
                        a != b for a, b in zip(actual[start:start+size], expected[start:start+size]))
                    actual = actual[:start] + expected[start:start+size] + actual[start+size:]
                if mode == "fast" and desc.fast_fp32:
                    actual, case["fast_comparison"] = compare_fp32(desc, expected, actual)
                if expected is not None and actual != expected:
                    pos = next(i for i, (x, y) in enumerate(zip(actual, expected)) if x != y)
                    raise AssertionError(f"{case['id']} {mode} disagrees with reference at {pos}")
                start, size = desc.segments[0]
                if expected is None and (actual[:start] != before[:start] or
                                         actual[start + size:] != before[start + size:]):
                    raise AssertionError(f"{case['id']} {mode} guard changed")

        todo = [c for c in self.cases.values() if c["kind"] != "fault"]
        for digest in {c["code"] for c in todo}:
            (self.tmp / (digest + ".cubin")).write_bytes(self.data[digest])
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for i, (case, future) in enumerate([(c, pool.submit(check, c)) for c in todo], 1):
                try:
                    future.result()
                except Exception as e:
                    raise RuntimeError(f"CPU preflight failed for {case['id']}") from e
                if i % 250 == 0 or i == len(todo):
                    print(f"CPU preflight {i}/{len(todo)} ({', '.join(modes)})", flush=True)

    def write(self, output, modes):
        runtime = {"__main__.py": b"from b200.collect import main\nmain()\n"}
        for name in ("__init__", "archive", "collect", "driver", "analyze"):
            runtime[f"b200/{name}.py"] = (HERE / (name + ".py")).read_bytes()
        runtime["README.md"] = (ROOT / "semu/docs/B200.md").read_bytes()
        rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        cases = sorted(self.cases.values(), key=lambda c: ORDER.index(c["suite"]))
        info = dict(schema=1, arch="sm100", revision=rev, cases=cases,
                    cpu_modes=modes, exclusions=self.excluded,
                    runtime={k: sha(v) for k, v in runtime.items()})
        output.parent.mkdir(parents=True, exist_ok=True)
        tmp = output.with_suffix(".tmp")
        with zipfile.ZipFile(tmp, "w") as z:
            def put(name, data):
                z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED,
                           compresslevel=9)
            for name, data in runtime.items():
                put(name, data)
            put("manifest.json", encode(info))
            for key, data in sorted(self.data.items()):
                put("data/" + key, data)
        bundle = Bundle(tmp)
        bundle.verify()
        bundle.zip.close()
        tmp.replace(output)
        digest = sha(output.read_bytes())
        Path(str(output) + ".sha256").write_text(f"{digest}  {output.name}\n")
        print(f"{output}: {len(cases)} cases, {output.stat().st_size} bytes, sha256 {digest}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT / "semu/build-b200/semu-b200.pyz")
    p.add_argument("--cli", type=Path, default=ROOT / "semu/build-rel/cli/semu")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--barrier-only", action="store_true")
    p.add_argument("--extra-service", action="store_true",
                   help="include B2R burst lengths and one to eight concurrent warps")
    p.add_argument("--check-capture", action="store_true",
                   help="check all exact images against the archived B200 run")
    p.add_argument("--all-modes", action="store_true")
    args = p.parse_args()
    if args.check_capture and args.barrier_only:
        p.error("--check-capture needs the numerical workloads")
    os.environ.update(CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    from . import barriers
    modes = ["precise", "mechanism", "fast"] if args.all_modes else ["precise"]
    with tempfile.TemporaryDirectory(prefix="semu-sm100-") as tmp:
        builder = Builder(Path(tmp))
        barriers.prepare(builder)
        if args.extra_service:
            barriers.extended_service(builder)
        if not args.barrier_only:
            from . import workloads
            workloads.prepare(builder)
        if args.check_capture:
            from . import evidence
            evidence.verify_references(builder.cases, ROOT / "notes/sm100/data/b200")
        print(Counter(c["suite"] for c in builder.cases.values()), flush=True)
        builder.verify_cpu(args.cli, args.jobs, modes)
        builder.write(args.out, modes)


if __name__ == "__main__":
    main()
