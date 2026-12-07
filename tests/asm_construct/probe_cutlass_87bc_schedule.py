"""Rebuild sm120a CUTLASS 87b/87c GemmUniversal cubins."""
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


INDIRECT = {"BRX", "BRXU", "JMX", "JMXU", "JMP"}


def opcode(text):
    return text.split()[0].upper().split(".")[0]


def reuse_pins(inst):
    if not inst.reuse_mask or "batch_t" not in inst.pins:
        return {}
    return {"batch_t": inst.pins["batch_t"], "yield_val": 0}


def allocate(function):
    model = model_for(sm120_backend()[0].db)
    instructions = []
    for inst, match in zip(function.instructions, function._matches(), strict=True):
        op = machine_operation(inst, match, model)
        pins = reuse_pins(inst)
        if op.external_fields or op.manual:
            pins.update({k: inst.controls[k] for k in op.external_fields})
            if (pins.get("rd_sb") == 7
                    and any(f == "rd_sb" and regs for f, regs in event_fields(op))):
                del pins["rd_sb"]
        instructions.append(replace(inst, pins=pins))
    return replace(function, instructions=tuple(instructions)).schedule()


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

    planned = function
    added = preserved = 0
    if reuse_mode != "off":
        reusable = function.plan_reuse(add=reuse_mode == "planned")
        planned = reusable.function
        added, preserved = len(reusable.added), len(reusable.preserved)
    first = allocate(planned)
    return section, function, planned, first, added, preserved, targets


def finalize(planned, first, original_controls):
    instructions = []
    extra = 0
    for inst, orig in zip(first.instructions, original_controls, strict=True):
        mask = inst.controls["req_bits"] | orig.controls["req_bits"]
        extra += mask != inst.controls["req_bits"]
        pins = {field: inst.controls[field] for field in ("wr_sb", "rd_sb")}
        pins.update(reuse_pins(inst))
        instructions.append(replace(inst, pins={**pins, "req_bits": mask}))
    final = replace(planned, instructions=tuple(instructions)).schedule()
    final.verify_schedule()
    return final, extra


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--first-pass-output", type=Path)
    parser.add_argument("--reuse", choices=("off", "preserve", "planned"),
                        default="planned")
    parser.add_argument("--function", default="",
                        help="only schedule GemmUniversal functions containing this substring")
    args = parser.parse_args()

    paths = [p.resolve() for p in
             (args.native, args.output, args.first_pass_output) if p]
    if len(paths) != len(set(paths)):
        parser.error("input and output paths must be distinct")

    raw_functions = sorted(
        (f for f in dump_cubin(str(args.native))
         if "GemmUniversal" in f.name and args.function in f.name),
        key=lambda f: f.name)
    if not raw_functions:
        raise ValueError("no GemmUniversal functions found")

    original = args.native.read_bytes()
    first_image = final_image = original
    section_words = {}
    total_added = total_preserved = total_extra = 0

    for raw in raw_functions:
        section, native_function, planned, first, added, preserved, targets = prepare(
            raw, args.native, args.reuse)
        final, extra = finalize(planned, first, native_function.instructions)
        section_words[raw.name] = (section, final.encode())
        first_image = replace_words(first_image, section, first.encode())
        final_image = replace_words(final_image, section, final.encode())
        total_added += added
        total_preserved += preserved
        total_extra += extra
        print(f"{len(raw.insts)} instructions, indirect={targets}, "
              f"reuse preserved={preserved}, added={added}, native req added={extra}")

    if args.first_pass_output:
        args.first_pass_output.write_bytes(first_image)
    args.output.write_bytes(final_image)

    for raw in raw_functions:
        section, words = section_words[raw.name]
        native = load_kernel(str(args.native), raw.name).words
        for (lo, hi), (old_lo, old_hi) in zip(words, native, strict=True):
            if lo != old_lo or ((hi ^ old_hi) & ~CONTROL):
                raise AssertionError(f"{raw.name}: non-control word changed")

    print(f"reuse mode={args.reuse}, preserved={total_preserved}, added={total_added}, "
          f"native req added={total_extra}")


if __name__ == "__main__":
    main()
