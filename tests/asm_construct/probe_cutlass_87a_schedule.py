"""Rebuild the 2976-instruction sm120a CUTLASS 87a fixture from its native cubin."""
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reuse", choices=("off", "preserve", "planned"),
                        default="planned",
                        help="drop, preserve, or extend native reuse annotations")
    args = parser.parse_args()
    paths = [p.resolve() for p in (args.native, args.output) if p]
    if len(paths) != len(set(paths)):
        parser.error("input and output paths must be distinct")
    raw, = [f for f in dump_cubin(str(args.native)) if len(f.insts) == 2976 and "GemmUniversal" in f.name]
    section = load_kernel(str(args.native), raw.name)
    original = args.native.read_bytes()
    # The BRX offset table in .nv.constant2 holds these three byte offsets.
    table = ELFReader(original).section(".nv.constant2." + raw.name)
    offsets = struct.unpack("<3I", table)
    assert offsets == (0x3f30, 0x2200, 0x1160)
    targets = {277: sorted(offset // 16 for offset in offsets)}
    function = import_sass(normalize_source(lift_function(raw)), controls="observed", indirect_targets=targets)
    assert function.instructions[277].mnemonic == "BRX" and function.encode() == section.words

    final = schedule_native_protocol(function, args.reuse)
    words = final.encode()
    for (lo, hi), (old_lo, old_hi) in zip(words, section.words, strict=True):
        assert lo == old_lo and not ((hi ^ old_hi) & ~CONTROL)
    args.output.write_bytes(replace_words(original, section, words))
    changed = sum(w != v for w, v in zip(words, section.words, strict=True))
    print(f"{changed}/{len(words)} controls changed")


if __name__ == "__main__":
    main()
