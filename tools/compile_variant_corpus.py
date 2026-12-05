#!/usr/bin/env python3
"""Compile repository CUDA probes into a temporary sm120 cube corpus.

The output is deliberately outside the repository by default.  The emitted
manifest records every source file, stable cubin name and first compile error,
so the exact successful subset can be reconstructed without hand-written
shell loops.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def compile_one(nvcc: str, arch: str, include: Path, output: Path, source: Path) -> dict:
    relative = source.relative_to(ROOT).as_posix()
    key = hashlib.sha256(relative.encode()).hexdigest()[:20]
    cubin = output / f"{key}.cubin"
    command = [
        nvcc,
        "-std=c++20",
        "-O3",
        f"-arch={arch}",
        "-cubin",
        f"-I{include}",
        "-o",
        str(cubin),
        relative,
    ]
    result = subprocess.run(command, capture_output=True, text=True, cwd=ROOT)
    if result.returncode == 0 and cubin.is_file():
        return {"source": relative, "cubin": cubin.name, "status": "ok"}
    cubin.unlink(missing_ok=True)
    first_error = next(
        (line.strip() for line in (result.stderr + result.stdout).splitlines() if line.strip()),
        f"nvcc exited {result.returncode}",
    )
    return {"source": relative, "status": "failed", "error": first_error}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT / "tests")
    parser.add_argument("--output", type=Path, default=Path("/tmp/sm120-v2-corpus"))
    parser.add_argument("--arch", default="sm_120")
    parser.add_argument("--nvcc", default="/usr/local/cuda/bin/nvcc")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--require-all", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    nvcc = shutil.which(args.nvcc) or args.nvcc
    if not Path(nvcc).is_file():
        parser.error(f"nvcc not found: {nvcc}")
    args.output.mkdir(parents=True, exist_ok=True)
    sources = sorted(args.source_root.rglob("*.cu"))
    if args.limit is not None:
        sources = sources[:args.limit]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [
            pool.submit(compile_one, nvcc, args.arch, ROOT, args.output, source)
            for source in sources
        ]
        records = sorted(
            (future.result() for future in futures),
            key=lambda item: item["source"],
        )
    ok = sum(record["status"] == "ok" for record in records)
    failed = len(records) - ok
    manifest = {
        "schema_version": 1,
        "target": "sm120",
        "arch": args.arch,
        "source_root": (
            args.source_root.resolve().relative_to(ROOT).as_posix()
            if args.source_root.resolve().is_relative_to(ROOT)
            else args.source_root.resolve().as_posix()
        ),
        "source_count": len(records),
        "compiled": ok,
        "failed": failed,
        "records": records,
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    if args.json:
        print(json.dumps(manifest, indent=2, sort_keys=True))
    else:
        print(
            f"compiled {ok}/{len(records)} sources into {args.output}; "
            f"{failed} failed"
        )
        for record in records:
            if record["status"] == "failed":
                print(f"FAIL {record['source']}: {record['error']}")
    if args.require_all and failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
