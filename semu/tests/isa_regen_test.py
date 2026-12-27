#!/usr/bin/env python3
"""Check that all native ISA tables, typed shapes and corpora are reproducible."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parents[1] / "tools"
FILES = ["isa_data.hpp", "isa_data.cpp", "isa_manifest.hpp",
         "isa_shapes.hpp", "isa_shapes_fill.hpp"]


def generate(db: Path, directory: Path) -> list[str]:
    paths = {120: db, 100: db.with_name("sm100.json"), 90: db.with_name("sm90.json")}
    subprocess.run([sys.executable, TOOLS / "gen_isa.py", "--shapes",
                    "--db", db, "--sm100-db", paths[100], "--sm90-db", paths[90],
                    "--output-dir", directory], check=True)
    files = list(FILES)
    for arch, path in paths.items():
        corpus = directory / f"corpus_sm{arch}.json"
        header = "isa_corpus.hpp" if arch == 120 else f"isa_corpus_sm{arch}.hpp"
        subprocess.run([sys.executable, TOOLS / "gen_corpus.py", "--db", path,
                        "--out", corpus, "--hpp", directory / header], check=True)
        rows = json.loads(corpus.read_bytes())
        failed = [r["variant_class"] for r in rows if not r["encoded"]]
        if failed:
            raise SystemExit(f"SM{arch} unsolved encodings: {failed}")
        files.extend([header, corpus.name])
    return files


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: isa_regen_test.py <sm120.json> <generated-dir>", file=sys.stderr)
        return 2
    db, committed = map(Path, sys.argv[1:])
    with tempfile.TemporaryDirectory() as directory:
        first = Path(directory) / "first"
        second = Path(directory) / "second"
        files = generate(db, first)
        generate(db, second)
        for filename in files:
            expected = (first / filename).read_bytes()
            if expected != (second / filename).read_bytes():
                raise SystemExit(f"{filename} differs between identical generator runs")
            if not filename.endswith(".json") and expected != (committed / filename).read_bytes():
                raise SystemExit(f"{committed / filename} is stale")
    print("OK: all generated ISA inputs match and are reproducible")
    return 0


if __name__ == "__main__":
    sys.exit(main())
