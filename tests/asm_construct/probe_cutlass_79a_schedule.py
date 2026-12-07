"""Rebuild the 2872-instruction sm120a CUTLASS 79a NVFP4 fixture."""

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


def same_noncontrol(got, want):
    mismatch = got[1] ^ want[1]
    if mismatch & ~CONTROL:
        return False
    if got[0] != want[0] and not (got[0] ^ want[0] == OMMA_REUSE):
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    paths = [p.resolve() for p in
             (args.native, args.output) if p]
    if len(paths) != len(set(paths)):
        parser.error("input and output paths must be distinct")

    raw, = [f for f in dump_cubin(str(args.native))
            if len(f.insts) == 2872 and "GemmUniversal" in f.name]
    section = load_kernel(str(args.native), raw.name)
    original = args.native.read_bytes()
    table = ELFReader(original).section(".nv.constant2." + raw.name)
    offsets = struct.unpack("<3I", table)
    assert offsets == (0x4170, 0x2370, 0x11f0)
    targets = {286: sorted(offset // 16 for offset in offsets)}
    function = import_sass(normalize_source(lift_function(raw)),
                           controls="observed", indirect_targets=targets)
    assert all(same_noncontrol(got, want) for got, want
               in zip(function.encode(), section.words, strict=True))

    final = schedule_native_protocol(function)
    words = final.encode()
    for got, want in zip(words, section.words, strict=True):
        assert same_noncontrol(got, want)
    args.output.write_bytes(replace_words(original, section, words))
    changed = sum(w != v for w, v in zip(words, section.words, strict=True))
    print(f"{changed}/{len(words)} controls changed")


if __name__ == "__main__":
    main()
