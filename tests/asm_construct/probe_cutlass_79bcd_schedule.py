"""Rebuild sm120a CUTLASS 79b/79c/79d GemmUniversal cubins."""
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


OMMA_REUSE = 1 << 51
INDIRECT = {"BRX", "BRXU", "JMX", "JMXU", "JMP"}


def opcode(text):
    return text.split()[0].upper().split(".")[0]


def same_noncontrol(got, want):
    if (got[1] ^ want[1]) & ~CONTROL:
        return False
    if got[0] != want[0] and not (got[0] ^ want[0] == OMMA_REUSE):
        return False
    return True


def targets_for(native, raw):
    indirect = [i for i, inst in enumerate(raw.insts)
                if opcode(inst.text) in INDIRECT]
    if not indirect:
        return {}
    if len(indirect) != 1:
        raise ValueError(f"{raw.name}: expected one indirect transfer, got {indirect}")
    table = ELFReader(native.read_bytes()).section(".nv.constant2." + raw.name)
    if len(table) % 4:
        raise ValueError(f"{raw.name}: invalid constant2 target table")
    offsets = struct.unpack(f"<{len(table) // 4}I", table)
    return {indirect[0]: sorted(offset // 16 for offset in offsets)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reuse", choices=("off", "preserve", "planned"),
                        default="off")
    parser.add_argument("--function", default="",
                        help="only schedule GemmUniversal functions containing this substring")
    args = parser.parse_args()
    if args.native.resolve() == args.output.resolve():
        parser.error("input and output paths must be distinct")

    raw_functions = sorted(
        (f for f in dump_cubin(str(args.native))
         if "GemmUniversal" in f.name and args.function in f.name),
        key=lambda f: f.name)
    if not raw_functions:
        raise ValueError("no GemmUniversal functions found")

    image = args.native.read_bytes()
    total_changed = 0
    for raw in raw_functions:
        section = load_kernel(str(args.native), raw.name)
        targets = targets_for(args.native, raw)
        function = import_sass(
            normalize_source(lift_function(raw)), controls="observed",
            indirect_targets=targets or None)
        for got, want in zip(function.encode(), section.words, strict=True):
            if not same_noncontrol(got, want):
                raise AssertionError(f"{raw.name}: lifted words differ from native section")

        scheduled = schedule_native_protocol(function, args.reuse)
        words = scheduled.encode()
        for got, want in zip(words, section.words, strict=True):
            if not same_noncontrol(got, want):
                raise AssertionError(f"{raw.name}: non-control word changed")
        image = replace_words(image, section, words)
        changed = sum(w != v for w, v in zip(words, section.words, strict=True))
        total_changed += changed
        print(f"{len(raw.insts)} instructions, indirect={targets}, "
              f"{changed}/{len(words)} controls changed")

    args.output.write_bytes(image)
    print(f"total changed={total_changed}")


if __name__ == "__main__":
    main()
