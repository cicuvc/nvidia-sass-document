#!/usr/bin/env python3
"""NCU suite. One launch per case. Save stdout from ncu --page raw --csv, then --extract."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import probe_gcc as pair
import probe_gcc_fetch as fetch
import probe_gcc_mixed as mixed
import probe_idc_dcc as both

METRICS = [
    "idc__requests", "idc__requests_lookup_miss", "sm__idc_divergent_instruction_replays",
    "sm__dcc_requests", "sm__dcc_requests_lookup_miss", "sm__icc_requests",
    "sm__icc_requests_lookup_miss",
]
for kind in ("constant", "instruction"):
    METRICS.extend(f"gcc__cache_requests_type_{kind}{suffix}" for suffix in
                   ("", "_lookup_hit", "_lookup_miss", "_lookup_miss_tag_hit",
                    "_lookup_miss_tag_miss"))
    METRICS.append(f"gcc__gcc2xbar_requests_type_{kind}")
FIELDS = [k+".sum" for k in METRICS]
PARAMS = {
    "data": ("first", "length", "offset", "gap"),
    "fetch": ("fetch_mode", "code_KiB", "laps", "seed"),
    "mixed": ("code_KiB", "data_KiB"),
    "stream": ("i_warps", "d_warps", "i_addresses"),
    "ring": ("i_lines", "d_lines"),
}


def mark(kind, *values):
    print("case", kind, *values, *([""]*(4-len(values))), sep=",", flush=True)


def main():
    for case in pair.cases():
        pair.run(*case)
        mark("data", *case)
    for seed, sizes in ((42, fetch.SIZES), (123, (96, 144, 256, 1024))):
        for mode, kib, laps, _ in fetch.sweep(seed, 1, sizes):
            mark("fetch", mode, kib, laps, seed)
    for code, data, *_ in mixed.sweep(42, profile=True):
        mark("mixed", code, data)
    for ni, nd, div in ((4,0,0),(0,8,0),(4,8,0),(8,16,0),(4,4,1),(4,4,4),(4,4,32)):
        both.run(ni,nd,"stream","stream",192,192,div)
        mark("stream",ni,nd,div)
    for i,d in ((32,64),(33,64),(32,65),(64,64),(32,128)):
        both.run(1,1,"ring","ring",192,192,0,i,d)
        mark("ring",i,d)


def extract(path):
    lines = Path(path).read_text().splitlines()
    cases = [x.split(",")[1:] for x in lines if x.startswith("case,")]
    data = list(csv.DictReader(x for x in lines if x.startswith('"')))[1:]
    if not data or len(cases) != len(data):
        raise RuntimeError((len(cases),len(data)))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    columns = list(dict.fromkeys(k for keys in PARAMS.values() for k in keys))
    writer.writerow(["experiment", *columns, *FIELDS])
    for i,(case,row) in enumerate(zip(cases, data)):
        kernel = "fetch" if case[0] == "fetch" else "bench"
        if row["Kernel Name"] != kernel or int(row["ID"]) != i or len(case)!=5:
            raise AssertionError((i,case,row["Kernel Name"]))
        values = dict(zip(PARAMS[case[0]], case[1:]))
        writer.writerow([case[0], *(values.get(key, "") for key in columns),
                         *(int(row[k].replace(",", "")) for k in FIELDS)])


if __name__ == "__main__":
    if sys.argv[1:] == ["--metrics"]:
        print(",".join(FIELDS))
    elif len(sys.argv)==3 and sys.argv[1]=="--extract":
        extract(sys.argv[2])
    elif len(sys.argv)==1:
        main()
    else:
        raise SystemExit("usage: profile_gcc.py [--metrics | --extract NCU.csv]")
