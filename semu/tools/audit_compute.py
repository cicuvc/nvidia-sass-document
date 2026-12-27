#!/usr/bin/env python3
"""Inventory SASS in local cubins and host libraries. No GPU or driver needed.

A handler identifies a dispatch path. The capability state gives the public
contract. Neither guarantees every operand combination or numerical result.
"""

import argparse
from bisect import bisect_right
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from semu.tools.cubin_images import cubin_images, text_sections  # noqa: E402


class Census:
    def __init__(self, stack, probe, arch):
        # The input can be gigabytes. Pipe it once per architecture, with
        # bounded output redirected to a file so concurrent writers can't
        # block on a full stdout pipe at shutdown.
        self.output = stack.enter_context(tempfile.TemporaryFile())
        self.process = stack.enter_context(subprocess.Popen(
            [probe, "count-variants", f"--arch={arch}"],
            stdin=subprocess.PIPE, stdout=self.output))
        self.starts = []
        self.locations = []
        self.images = self.slots = 0

    def add(self, path, image, sections):
        self.images += 1
        for name, text in text_sections(sections):
            self.starts.append(self.slots)
            self.locations.append((str(path), image, name))
            self.process.stdin.write(text)
            self.slots += len(text) // 16

    def report(self):
        self.process.stdin.close()
        if self.process.wait():
            raise subprocess.CalledProcessError(self.process.returncode, self.process.args)
        self.output.seek(0)
        result = json.load(self.output)
        if result["slots"] != self.slots:
            raise ValueError("instruction count does not match the probe input")
        counts = Counter()
        for row in result["rows"]:
            index = bisect_right(self.starts, row["first"]) - 1
            row["path"], row["image"], row["section"] = self.locations[index]
            row["pc"] = 16 * (row["first"] - self.starts[index])
            counts[row["kind"]] += row["count"]
            if row["kind"] == "decoded":
                counts[row["state"]] += row["count"]
                if not row["handler"]:
                    counts["no_handler"] += row["count"]
        result.update(images=self.images, sections=len(self.starts), counts=dict(counts))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--probe", type=Path, default=Path("semu/build/cli/semu_probe"))
    parser.add_argument("--cuobjdump", default="cuobjdump")
    parser.add_argument("--batch-size", type=int, default=32,
                        help="images per cuobjdump extraction")
    parser.add_argument("--json", action="store_true", help="include every variant and sample word")
    parser.add_argument("--strict", action="store_true",
                        help="fail on nonzero undecodable slots or missing dispatch handlers")
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")

    targets = {}
    with ExitStack() as stack:
        for path in args.inputs:
            for arch, image, sections in cubin_images(path, args.cuobjdump, args.batch_size):
                if arch not in targets:
                    targets[arch] = Census(stack, args.probe, arch)
                targets[arch].add(path, image, sections)
        if not any(t.slots for t in targets.values()):
            parser.error("no supported CUDA text sections")
        reports = [targets[key].report() for key in sorted(targets)]

    failed = False
    if args.json:
        print(json.dumps(reports, indent=2, sort_keys=True))
    for report in reports:
        if not args.json:
            print(report["arch"], json.dumps({k: v for k, v in report.items()
                                              if k not in {"arch", "rows"}}, sort_keys=True))
        for row in report["rows"]:
            if row["kind"] == "zero" or row.get("handler"):
                continue
            failed = True
            if not args.json:
                name = row.get("variant_class", row["kind"])
                print(f"  {name} x{row['count']}  {row['path']} {row['image']} "
                      f"{row['section']}+{row['pc']:#x}  {row['lo']} {row['hi']}")
    return int(failed and args.strict)


if __name__ == "__main__":
    sys.exit(main())
