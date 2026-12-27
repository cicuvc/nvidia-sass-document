#!/usr/bin/env python3
"""Scan embedded cubins in local CUDA libraries for sparse matrix instructions.

Run from the repository root. Only code with a candidate opcode goes to
semu_probe. No library function is loaded into the host process or launched.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassdbg.lift import _elf_sections  # noqa: E402

HELPERS = {"SCATTER", "GATHER", "BITEXTRACT", "GENMETADATA", "SPMETADATA"}
TYPES = ("sm90", "sm100", "sm120")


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


def _cubins(library, cuobjdump, batch_size):
    listing = subprocess.check_output([cuobjdump, "--list-elf", library], text=True)
    pattern = re.compile(r"ELF file\s+\d+: ([\w.-]+\.sm_(90|100|120)[af]?\.cubin)")
    names = [(match[1], "sm" + match[2]) for line in listing.splitlines()
             if (match := pattern.fullmatch(line.strip()))]
    if not names:
        print(f"Skipping {library} with no matching ELF images", file=sys.stderr)
        return
    # Temporary files are deleted after each batch. Blackwell libraries can
    # contain many images with debug/metadata sections but no .text payload.
    for start in range(0, len(names), batch_size):
        group = names[start:start + batch_size]
        with tempfile.TemporaryDirectory(prefix="semu-sparse-") as tmp:
            wanted = ','.join(name for name, _ in group)
            subprocess.run([cuobjdump, "--extract-elf", wanted, library], cwd=tmp,
                           check=True, stdout=subprocess.DEVNULL)
            for name, arch in group:
                yield arch, _elf_sections((Path(tmp) / name).read_bytes())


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
    candidates = {arch: _candidates(args.cli, arch) for arch in TYPES}
    words, stats = defaultdict(Counter), defaultdict(Counter)
    images = (image for library in args.libraries
              for image in _cubins(library.resolve(), args.cuobjdump, args.batch_size))
    for arch, sections in images:
        stats[arch]["cubins"] += 1
        selected = candidates[arch]
        for name, text in sections.items():
            if not (name == ".text" or name.startswith(".text.")) or not text:
                continue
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
