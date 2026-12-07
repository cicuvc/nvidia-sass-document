"""Rebuild the 2976-instruction sm120a CUTLASS 87a fixture from its native cubin."""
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


def reuse_pins(inst):
    if not inst.reuse_mask:
        return {}
    return {"batch_t": inst.pins["batch_t"], "yield_val": 0}


def allocate(function):
    # The protocol instructions carry caller-owned physical SB numbers.
    # A native rd=7 leaves the conservative allocator free to protect actual
    # source operands from a later overwrite. All ordinary controls are holes.
    model = model_for(sm120_backend()[0].db)
    instructions = []
    for inst, match in zip(function.instructions, function._matches(), strict=True):
        op = machine_operation(inst, match, model)
        pins = reuse_pins(inst)
        if op.external_fields or op.manual:
            pins.update({k: inst.controls[k] for k in op.external_fields})
            if pins.get("rd_sb") == 7 and any(f == "rd_sb" and regs for f, regs in event_fields(op)):
                del pins["rd_sb"]
        instructions.append(replace(inst, pins=pins))
    return replace(function, instructions=tuple(instructions)).schedule()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--first-pass-output", type=Path,
                        help="also save the first pass for a differential launch")
    parser.add_argument("--reuse", choices=("off", "preserve", "planned"),
                        default="planned",
                        help="drop, preserve, or extend native reuse annotations")
    args = parser.parse_args()
    paths = [p.resolve() for p in (args.native, args.output, args.first_pass_output) if p]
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

    planned = function
    added = preserved = 0
    if args.reuse != "off":
        reusable = function.plan_reuse(add=args.reuse == "planned")
        planned = reusable.function
        added, preserved = len(reusable.added), len(reusable.preserved)

    first = allocate(planned)
    if args.first_pass_output:
        args.first_pass_output.write_bytes(replace_words(original, section, first.encode()))

    # Treat native waits as caller-supplied protocol obligations. Their union
    # with register waits can introduce new claim-to-wait distance constraints.
    instructions = []
    extra = 0
    for inst, orig in zip(first.instructions, function.instructions, strict=True):
        mask = inst.controls["req_bits"] | orig.controls["req_bits"]
        extra += mask != inst.controls["req_bits"]
        pins = {field: inst.controls[field] for field in ("wr_sb", "rd_sb")}
        pins.update(reuse_pins(inst))
        instructions.append(replace(inst, pins={**pins, "req_bits": mask}))
    final = replace(planned, instructions=tuple(instructions)).schedule()
    final.verify_schedule()
    words = final.encode()
    for (lo, hi), (old_lo, old_hi) in zip(words, section.words, strict=True):
        assert lo == old_lo and not ((hi ^ old_hi) & ~CONTROL)
    args.output.write_bytes(replace_words(original, section, words))
    changed = sum(w != v for w, v in zip(words, section.words, strict=True))
    print(f"{changed}/{len(words)} controls changed, native req added at {extra} instructions")
    print(f"reuse mode={args.reuse}, preserved={preserved}, added={added}")


if __name__ == "__main__":
    main()
