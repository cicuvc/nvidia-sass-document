"""Rebuild sm120a CUTLASS 87b/87c GemmUniversal cubins."""
import argparse
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import import_sass
from cutlass_completion import schedule_native_protocol
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin, lift_function, normalize_source
from test_reschedule_cubin import CONTROL, replace_words
from tools.cubin_reader import ELFReader


INDIRECT = {"BRX", "BRXU", "JMX", "JMXU", "JMP"}


def opcode(text):
    return text.split()[0].upper().split(".")[0]


def prepare(raw, native_bytes, reuse_mode):
    section = load_kernel(str(native_bytes), raw.name)
    targets = {}
    indirect = [i for i, inst in enumerate(raw.insts) if opcode(inst.text) in INDIRECT]
    if indirect:
        if len(indirect) != 1:
            raise ValueError(f"{raw.name}: expected one indirect transfer, got {indirect}")
        table = ELFReader(native_bytes.read_bytes()).section(".nv.constant2." + raw.name)
        if len(table) % 4:
            raise ValueError(f"{raw.name}: invalid constant2 target table")
        offsets = struct.unpack(f"<{len(table) // 4}I", table)
        targets[indirect[0]] = sorted(offset // 16 for offset in offsets)
    function = import_sass(
        normalize_source(lift_function(raw)), controls="observed",
        indirect_targets=targets or None)
    if function.encode() != section.words:
        raise AssertionError(f"{raw.name}: lifted words differ from native section")

    return section, schedule_native_protocol(function, reuse_mode), targets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reuse", choices=("off", "preserve", "planned"),
                        default="planned")
    parser.add_argument("--function", default="",
                        help="only schedule GemmUniversal functions containing this substring")
    args = parser.parse_args()

    paths = [p.resolve() for p in
             (args.native, args.output) if p]
    if len(paths) != len(set(paths)):
        parser.error("input and output paths must be distinct")

    raw_functions = sorted(
        (f for f in dump_cubin(str(args.native))
         if "GemmUniversal" in f.name and args.function in f.name),
        key=lambda f: f.name)
    if not raw_functions:
        raise ValueError("no GemmUniversal functions found")

    original = args.native.read_bytes()
    final_image = original
    section_words = {}
    for raw in raw_functions:
        section, scheduled, targets = prepare(raw, args.native, args.reuse)
        words = scheduled.encode()
        section_words[raw.name] = (section, words)
        final_image = replace_words(final_image, section, words)
        print(f"{len(words)} instructions, indirect={targets}, reuse={args.reuse}")
    args.output.write_bytes(final_image)

    for raw in raw_functions:
        section, words = section_words[raw.name]
        native = load_kernel(str(args.native), raw.name).words
        for (lo, hi), (old_lo, old_hi) in zip(words, native, strict=True):
            if lo != old_lo or ((hi ^ old_hi) & ~CONTROL):
                raise AssertionError(f"{raw.name}: non-control word changed")


if __name__ == "__main__":
    main()
