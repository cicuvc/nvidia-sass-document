"""Rebuild the 2872-instruction sm120a CUTLASS 79a NVFP4 fixture."""

import argparse
from dataclasses import replace
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import import_sass
from assembler.catalog_v2 import sm120_backend
from assembler.cfg_schedule import event_fields
from assembler.sass_dependencies import machine_operation
from assembler.sass_latencies import model_for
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


def allocate(function):
    model = model_for(sm120_backend()[0].db)
    instructions = []
    for inst, match in zip(function.instructions, function._matches(), strict=True):
        op = machine_operation(inst, match, model)
        pins = {}
        if op.external_fields or op.manual:
            pins = {k: inst.controls[k] for k in op.external_fields}
            if (pins.get("rd_sb") == 7
                    and any(f == "rd_sb" and regs for f, regs in event_fields(op))):
                del pins["rd_sb"]
        instructions.append(replace(inst, pins=pins))
    return replace(function, instructions=tuple(instructions)).schedule(
        indirect_policy="drain")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--first-pass-output", type=Path,
                        help="also save the first pass for differential launch")
    args = parser.parse_args()

    paths = [p.resolve() for p in
             (args.native, args.output, args.first_pass_output) if p]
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

    first = allocate(function)
    if args.first_pass_output:
        args.first_pass_output.write_bytes(
            replace_words(original, section, first.encode()))

    instructions = []
    extra = 0
    for inst, orig in zip(first.instructions, function.instructions, strict=True):
        mask = inst.controls["req_bits"] | orig.controls["req_bits"]
        extra += mask != inst.controls["req_bits"]
        pins = {field: inst.controls[field] for field in ("wr_sb", "rd_sb")}
        instructions.append(replace(inst, pins={**pins, "req_bits": mask}))
    final = replace(function, instructions=tuple(instructions)).schedule(
        indirect_policy="drain")
    final.verify_schedule(indirect_policy="drain")
    words = final.encode()
    for got, want in zip(words, section.words, strict=True):
        assert same_noncontrol(got, want)
    args.output.write_bytes(replace_words(original, section, words))
    changed = sum(w != v for w, v in zip(words, section.words, strict=True))
    print(f"{changed}/{len(words)} controls changed, native req added at {extra} instructions")


if __name__ == "__main__":
    main()
