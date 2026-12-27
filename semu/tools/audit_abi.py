#!/usr/bin/env python3
"""Inventory the CUDA ELF metadata used by local cubins and host libraries.

This is a static companion to audit_compute.py. It shares the image selection
and extraction rules. It does not load the host library, execute a kernel or
infer the behaviour of an external function.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from semu.tools.cubin_images import cubin_images  # noqa: E402

BINDINGS = {0: "LOCAL", 1: "GLOBAL", 2: "WEAK"}
FORMATS = {1: "NVAL", 2: "BVAL", 3: "HVAL", 4: "SVAL"}


def attributes(data):
    """Yield EIATTR numbers and formats, including attributes unknown to semu."""
    pos = 0
    while pos < len(data):
        if pos + 4 > len(data):
            raise ValueError(f"partial EIATTR header at {pos:#x}")
        fmt, kind, value = struct.unpack_from("<BBH", data, pos)
        if not fmt and not any(data[pos:]):
            return
        if fmt not in FORMATS:
            raise ValueError(f"unknown EIATTR format {fmt} at {pos:#x}")
        end = pos + 4 + (value if fmt == 4 else 0)
        if end > len(data):
            raise ValueError(f"truncated EIATTR {kind:#x} at {pos:#x}")
        yield kind, fmt
        pos = end


def metadata_rows(sections):
    """Yield (category, key, section) for ptxas' primary .symtab layout."""
    strings = sections.get(".strtab", b"")
    symbols = []
    for offset, info, other, index, _, _ in struct.iter_unpack("<IBBHQQ", sections.get(".symtab", b"")):
        end = strings.find(b"\0", offset)
        if end == -1:
            raise ValueError(f"invalid .strtab offset {offset}")
        name = strings[offset:end].decode("utf-8", "replace")
        symbols.append((name, index))
        # STO_ENTRY is independent of the ELF symbol binding.
        if index and info & 15 == 2 and other & 0x10 and ".text." + name in sections:
            yield "entry", BINDINGS.get(info >> 4, str(info >> 4)), ".text." + name
    for section, data in sections.items():
        if section == ".nv.info" or section.startswith(".nv.info."):
            category = "device_attr" if section == ".nv.info" else "function_attr"
            for kind, fmt in attributes(data):
                yield category, f"0x{kind:02x} {FORMATS[fmt]}", section
        elif section.startswith((".rel.", ".rela.")) and ".debug" not in section:
            # Group all .text.<name> together, keeping .nv.constantN distinct.
            _, family, target = section.split(".", 2)
            if target.startswith("text."):
                target = "text"
            elif target.startswith("nv."):
                target = ".".join(target.split(".", 2)[:2])
            layout = "<QQq" if family == "rela" else "<QQ"
            for _, info, *_ in struct.iter_unpack(layout, data):
                kind = info & 0xffffffff
                index = info >> 32
                yield "relocation", f"{family} .{target} 0x{kind:02x}", section
                if index:
                    if index >= len(symbols):
                        raise ValueError(f"invalid .symtab index {index} in {section}")
                    name, defined = symbols[index]
                    if not defined and name:
                        yield "external_reference", name, section


def inventory(inputs, cuobjdump, batch_size):
    totals = defaultdict(Counter)
    first = {}
    images = Counter()
    for path in inputs:
        for arch, image, sections in cubin_images(path, cuobjdump, batch_size):
            images[arch] += 1
            try:
                for category, key, section in metadata_rows(sections):
                    totals[arch][category, key] += 1
                    first.setdefault((arch, category, key), (str(path), image, section))
            except (ValueError, struct.error) as error:
                raise ValueError(f"{path} {image}: {error}") from error
    for arch in sorted(images):
        rows = []
        for (category, key), count in sorted(totals[arch].items()):
            path, image, section = first[arch, category, key]
            rows.append(dict(category=category, key=key, count=count,
                             path=path, image=image, section=section))
        yield dict(arch=arch, images=images[arch], rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--cuobjdump", default="cuobjdump")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--json", action="store_true", help="include the first image and section for each row")
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    reports = list(inventory(args.inputs, args.cuobjdump, args.batch_size))
    if not reports:
        parser.error("no supported CUDA ELF images")
    if args.json:
        print(json.dumps(reports, indent=2))
        return
    for report in reports:
        print(report["arch"], report["images"], "images")
        for row in report["rows"]:
            print(f"  {row['category']:<18} {row['count']:>9}  {row['key']}")


if __name__ == "__main__":
    main()
