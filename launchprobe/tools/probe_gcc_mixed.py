#!/usr/bin/env python3
"""Time an unchanged 128-load chain while growing a NOP prefix outside its clocks."""
import argparse
import csv
import sys

from probe_constant_cache import rings


def sweep(seed, profile=False):
    sizes = (4, 60, 72, 96, 112, 128, 144) if profile else (4, 32, 60, 64, 68, 72, 80, 96, 112, 128, 144)
    for code in sizes:
        amounts = (16, 32, 64, 96) if profile else (12, 16, 20, 24, 28, 32, 36, 40, 48, 52, 56,
                                                   60, 64, 72, 80, 96, 112, 120, 128, 144, 192)
        configs = [(kib*4, 256, seed) for kib in amounts]
        for (nodes, _, _), t in rings("X", 41, configs, views=4, loop_kib=code):
            yield code, nodes//4, *(round(t[i], 3) for i in (4,20,36))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,default=42)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout,lineterminator="\n")
    writer.writerow("code_KiB data_KiB p10 p50 p90".split())
    for row in sweep(args.seed):
        writer.writerow(row)
        sys.stdout.flush()
