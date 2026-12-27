#!/usr/bin/env python3
"""Scan embedded cubins in local CUDA libraries for sparse matrix instructions.

Run from the repository root. Only code with a candidate opcode goes to
semu_probe. No library function is loaded into the host process or launched.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from semu.tools.cubin_images import TARGETS, cubin_images, text_sections  # noqa: E402

HELPERS = {"SCATTER", "GATHER", "BITEXTRACT", "GENMETADATA", "SPMETADATA"}


def _candidates(cli, arch):
    data = subprocess.check_output([cli, "capability", f"--arch={arch}", "--json"])
    return {row["opcode"] for row in json.loads(data)["rows"]
            if row["mnemonic"] in HELPERS or
            ("MMA" in row["mnemonic"] and "_sp" in row["variant_class"])}


def _decoded(probe, arch, counts):
    # Distinct register allocations and control words produce many raw
    # encodings of a single variant. Keep the JSON batches bounded.
    words = list(counts)
    for start in range(0, len(words), 512):
        group = words[start:start + 512]
        lines = ''.join(f"{lo:#x} {hi:#x}\n" for lo, hi in group)
        data = subprocess.check_output([probe, "decode-json", f"--arch={arch}"],
                                       input=lines, text=True)
        for word, line in zip(group, data.splitlines(), strict=True):
            decoded = json.loads(line)
            op = decoded["mnemonic"]
            if op in HELPERS:
                yield op, counts[word]
            elif "_sp" in decoded["variant_class"]:
                mods = {m["slot"]: m["value"] for m in decoded["modifiers"]}
                layout = "TID"
                if mods.get("spformat"):
                    args = {a["slot"]: a["value"] for a in decoded["operands"]}
                    layout = f"REGOFFSET.id{args.get('id', '?')}"
                yield f"{op}.SP.{layout}", counts[word]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("libraries", type=Path, nargs="+")
    parser.add_argument("--batch-size", type=int, default=16,
                        help="images per cuobjdump extraction in a temporary directory")
    parser.add_argument("--cli", type=Path, default=Path("semu/build/cli/semu"))
    parser.add_argument("--probe", type=Path, default=Path("semu/build/cli/semu_probe"))
    parser.add_argument("--cuobjdump", default="cuobjdump")
    args = parser.parse_args()
    if args.batch_size <= 0:
        parser.error("--batch-size must be positive")
    candidates = {arch: _candidates(args.cli, arch) for arch in TARGETS}
    words, stats = defaultdict(Counter), defaultdict(Counter)
    images = (image for library in args.libraries
              for image in cubin_images(library, args.cuobjdump, args.batch_size))
    for arch, _, sections in images:
        stats[arch]["cubins"] += 1
        selected = candidates[arch]
        for _, text in text_sections(sections):
            stats[arch]["sections"] += 1
            stats[arch]["instructions"] += len(text) // 16
            for lo, hi in struct.iter_unpack("<QQ", text):
                if ((lo & 4095) | ((hi >> 27 & 1) << 12)) in selected:
                    words[arch][lo, hi] += 1

    if not stats:
        raise ValueError("no supported embedded cubins")
    for arch in sorted(stats):
        report = stats[arch]
        report["helpers"] = 0
        for op, count in _decoded(args.probe, arch, words[arch]):
            report[op] += count
            if op in HELPERS:
                report["helpers"] += count
        print(arch, json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
