#!/usr/bin/env python3
"""Short NCU run. One launch per printed row. Never profile the host-gated kernels."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from probe_constant_cache import rings
from probe_cmem_scope import ORDER, topology
from probe_icc_scope import measure


def main():
    for path in ("X", "XU"):
        for views, nodes in ((1, (16, 64, 128)), (8, (512, 1024))):
            configs = [(n, 256, 42) for n in nodes]
            for (n, _, _), _times in rings(path, 41, configs, views):
                print(f"case,{path},{views},{n}", flush=True)
    for size in (24, 48, 72):
        for row in measure(size, topology(ORDER), 0, 1):
            print(f"case,icc,{size},{row[1]},{row[4]}", flush=True)


def extract(file):
    """Select measured sums from --page raw --csv, without process metadata."""
    lines = Path(file).read_text().splitlines()
    cases = [line.split(",")[1:] for line in lines if line.startswith("case,")]
    data = list(csv.DictReader(line for line in lines if line.startswith('"')))[1:]
    if not data or len(data) != len(cases):
        raise ValueError("expected one NCU row per printed case")
    fields = [k for k in data[0] if k.endswith(".sum") and
              k.startswith(("idc__", "sm__dcc", "sm__icc", "gcc__"))]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["path", "views", "nodes", "KiB_each", "relation", "code", *fields])
    for case, row in zip(cases, data):
        if case[0] == "icc":
            meta = ["icc", "", "", *case[1:]]
        else:
            meta = [*case, "", "", ""]
        writer.writerow([*meta, *(row[k] for k in fields)])


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--extract":
        extract(sys.argv[2])
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit("usage: profile_cmem_scope.py [--extract NCU.csv]")
