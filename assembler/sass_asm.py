#!/usr/bin/env python3
"""SM120 SASS assembler CLI.

Usage:
  python3 -m assembler.sass_asm input.sass [-o output.cubin]
"""
import argparse
import json
import struct
import sys
from pathlib import Path

from .sass_parser import Lexer
from .sass_matcher import MatchError
from .sass_encoder import EncodeError
from .sass_elf import ElfError
from .operand import OperandKind


def fmt_operand(op) -> str:
    kind = op.kind
    if kind == OperandKind.REG:
        if op.regs:
            return "{" + ", ".join("RZ" if r == 255 else f"R{r}" for r in op.regs) + "}"
        s = f"R{op.value}" if op.value != 255 else "RZ"
        return s
    if kind == OperandKind.UREG:
        if op.regs:
            return "{" + ", ".join("URZ" if r in (63, 255) else f"UR{r}" for r in op.regs) + "}"
        s = "URZ" if op.value in (63, 255) else f"UR{op.value}"
        return s
    if kind == OperandKind.INDEXED_RF:
        s = "URZ" if op.value in (63, 255) else f"UR{op.value}"
        return f"R[{s}]"
    if kind == OperandKind.PRED:
        return f"P{op.value}" if op.value != 7 else "PT"
    if kind == OperandKind.UPRED:
        return f"UP{op.value}" if op.value != 7 else "UPT"
    if kind == OperandKind.IMM_U:
        if op.value < 10:
            return str(op.value)
        return f"0x{op.value:x}"
    if kind == OperandKind.IMM_S:
        return str(op.value)
    if kind == OperandKind.IMM_F32:
        return f"0f{op.value}"
    if kind == OperandKind.SPECIAL_REG:
        return str(op.value)
    if kind == OperandKind.CONST_BANK:
        return f"c[0x{op.offset:x}]"  # simplified
    if kind == OperandKind.MEM_DESC:
        if op.regs:
            return "desc[{" + ", ".join("URZ" if r == 255 else f"UR{r}" for r in op.regs) + "}]"
        return "desc[URZ]" if op.value in (63, 255) else f"desc[UR{op.value}]"
    if kind == OperandKind.MEM_ADDR:
        off = f"+0x{op.offset:x}" if op.offset >= 0 else f"-0x{-op.offset:x}"
        if op.regs:
            base = "{" + ", ".join(f"R{r}" for r in op.regs) + "}"
            return f"[{base}{off}]"
        return f"[R{op.value}.64{off}]"
    return f"<?{kind.name}>"


def fmt_operand_dbg(op) -> str:
    base = fmt_operand(op)
    extra = ""
    if op.negated:
        extra = " neg"
    if op.absolute:
        extra += " abs"
    return f"{base:<20} kind={op.kind.name:<12} val={op.value} w={op.width}{extra}"


def dump_instructions(insts, verbose=False) -> None:
    for i, inst in enumerate(insts):
        if inst.label:
            print(f"{inst.label}:")
            if inst.mnemonic == "_label_":
                continue
        parts = [inst.mnemonic]
        if inst.modifiers:
            parts.append("." + ".".join(inst.modifiers))
        if inst.operands:
            parts.append(" ")
            parts.append(", ".join(fmt_operand(o) for o in inst.operands))
        line = "".join(parts)
        s = inst.sched
        req = ",".join(str(r) for r in sorted(s.req_bits)) if s.req_bits else ""
        bracket = f"[{s.wr_sb}:{s.rd_sb}:{{{req}}}:{s.stall}:{s.yield_val}]"
        print(f"  [{i:3d}] {line};{bracket}")
        if verbose:
            for o in inst.operands:
                print(f"         {fmt_operand_dbg(o)}")


def main() -> int:
    ap = argparse.ArgumentParser(description="SASS assembler (sm90/sm120)")
    ap.add_argument("input", type=str, help="Input .sass file")
    ap.add_argument("-o", "--output", type=str, default=None, help="Output .cubin path")
    ap.add_argument("-n", "--kernel-name", type=str, default="my_kernel", help="Kernel name")
    ap.add_argument("--arch", type=str, default=None,
                    help="Target arch: sm90 or sm120 (default: process arch)")
    ap.add_argument("--template", type=str, default=None, help="Minimal cubin template path (required for -o)")
    ap.add_argument("--dump-text", type=str, default=None, help="Dump raw instruction bytes to file (no ELF)")
    ap.add_argument("--dump", action="store_true", default=True, help="Dump parsed instructions")
    ap.add_argument("-v", "--verbose", action="store_true", help="Verbose operand detail")
    ap.add_argument("--debug-tokens", action="store_true", help="Dump raw tokens")
    ap.add_argument("--auto-schedule", action="store_true",
                    help="Synthesize sm_120 control codes for in-kernel control flow")
    ap.add_argument("--latency-profile", action="append", type=Path, metavar="JSON",
                    help="Optional GPR RAW gap profile for scheduling or verification (repeat for rule libraries)")
    ap.add_argument("--verify-schedule", action="store_true",
                    help="Verify encoded sm_120 stalls and scoreboard controls on every modeled path")
    ap.add_argument("--indirect-target", action="append", default=[], metavar="SITE=DEST,...",
                    help="Possible in-kernel jump targets, by label or zero-based instruction index")
    ap.add_argument("--indirect-policy", choices=("require", "drain"), default="require",
                    help="Unknown indirect targets: require explicit targets or drain all SBs at the transfer")
    ap.add_argument("--instruction-inputs", type=Path, metavar="JSON",
                    help="sm120 caller inputs keyed by final instruction index or label")
    ap.add_argument("--no-check-deps", action="store_true",
                    help="Disable the scoreboard dependency checker")
    ap.add_argument("--strict-deps", action="store_true",
                    help="Treat dependency warnings as errors (exit 1)")
    args = ap.parse_args()

    indirect_targets = {}
    for mapping in args.indirect_target:
        site, sep, targets = mapping.partition('=')
        refs = [v.strip() for v in [site, *targets.split(',')]]
        if not sep or not all(refs):
            ap.error("--indirect-target expects SITE=DEST,...")
        site, *targets = [int(v) if v.isdecimal() else v for v in refs]
        if site in indirect_targets:
            ap.error(f"duplicate indirect site {site}")
        indirect_targets[site] = targets

    # The matcher is architecture-specific.  Select it before parsing and
    # matching (the old CLI switched only immediately before encoding).
    from . import arch
    if args.arch:
        arch.set_arch(args.arch)

    path = Path(args.input)
    if not path.exists():
        print(f"error: {path} not found", file=sys.stderr)
        return 1

    source = path.read_text()
    if args.debug_tokens:
        lexer = Lexer(source)
        tokens = lexer.tokenize()
        print(f"Tokens ({len(tokens)}):")
        for t in tokens:
            print(f"  {t.type:15} {t.text!r}")

    from . import _prepare_program, _emit
    try:
        inputs = None
        if args.instruction_inputs:
            data = json.loads(args.instruction_inputs.read_text())
            if not isinstance(data, dict):
                raise ValueError("--instruction-inputs expects a JSON object")
            inputs = {int(key) if key.isdecimal() else key: value for key, value in data.items()}
            if len(inputs) != len(data):
                raise ValueError("duplicate instruction input index")
        program, matcher, encoder = _prepare_program(
            source, name=args.kernel_name, auto_schedule=args.auto_schedule,
            verify=args.verify_schedule, indirect_targets=indirect_targets,
            indirect_policy=args.indirect_policy, instruction_inputs=inputs,
            latency_profile=args.latency_profile)
        result = _emit(program, matcher, encoder, not args.no_check_deps,
                       args.strict_deps, indirect_targets, args.indirect_policy)
    except (OSError, SyntaxError, ValueError, MatchError, EncodeError, ElfError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    kernel = program.kernel if program.declared else None
    insts = program.instructions
    instruction_count = len(insts)
    if args.dump:
        label = f"kernel {kernel.name}" if kernel else f"{instruction_count} instruction(s)"
        print(f"Parsed {label}:\n")
        for inst, match, offset in program.rows:
            if inst.label:
                print(f"{inst.label}:")
                if inst.mnemonic == "_label_":
                    continue
            parts = [inst.mnemonic]
            if inst.modifiers:
                parts.append("." + ".".join(inst.modifiers))
            if inst.operands:
                parts.append(" ")
                parts.append(", ".join(fmt_operand(o) for o in inst.operands))
            line = "".join(parts)
            if inst.pred is not None:
                prefix = "UP" if inst.pred_uniform else "P"
                pred = "T" if inst.pred == 7 else str(inst.pred)
                line = f"@{'!' if inst.pred_not else ''}{prefix}{pred} {line}"
            s = inst.sched
            req = ",".join(str(r) for r in sorted(s.req_bits)) if s.req_bits else ""
            bracket = f"[{s.wr_sb}:{s.rd_sb}:{{{req}}}:{s.stall}:{s.yield_val}]"
            cls = match.variant["class"]
            print(f"  [{offset // 16:3d}] {line:55s};{bracket:25s} → {cls}")
            if args.verbose:
                for k, v in list(match.slot_map.items())[:8]:
                    print(f"         {k:20s} = {v}")

    encoded = result.encoded
    if args.dump:
        for i, inst in enumerate(insts):
            if inst.mnemonic == "_label_":
                continue
            lo, hi = encoded[i]
            print(f"         lo=0x{lo:016x}  hi=0x{hi:016x}")

    if args.dump_text:
        raw = b"".join(struct.pack("<QQ", lo, hi)
                       for inst, (lo, hi) in zip(insts, encoded)
                       if not inst.mnemonic.startswith("_"))
        Path(args.dump_text).write_bytes(raw)
        print(f"\nWrote {len(raw) // 16} raw instructions "
              f"({len(raw)} bytes) to {args.dump_text}")

    if args.output:
        Path(args.output).write_bytes(result.code)
        print(f"\nWrote {args.output}: {len(result.code)} bytes, kernel={result.kernel_name}")
    else:
        nfo = kernel.name if kernel else f"{instruction_count} instructions"
        print(f"\nParsed {nfo} — no output path given (use -o)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
