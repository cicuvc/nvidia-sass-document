"""Checked SASS snippets for a small, side-effect-free integer subset.

Only validated, canonical tokens enter the assembler. Pure low-word
arithmetic uses polynomial comparison. Mixed bit operations use bounded
decision diagrams. An inconclusive check never accepts an edit.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
import re

from .model import Inst, Reg


class SequenceError(ValueError):
    pass


class Unproved(SequenceError):
    def __init__(self, witness, *, reason=None):
        self.witness = witness
        super().__init__(reason or ("different i32 result" if witness else "cannot prove equal i32 results"))


_MASK = (1 << 32) - 1
_ARITHMETIC = {"MOV": 2, "MOV32I": 2, "IADD": 4, "IADD3": 4, "IMAD": 4}
_SHIFTS = {f"SHF.{direction}{wrap}.{fmt}{half}"
           for direction, wrap, fmt, half in product(("L", "R"), ("", ".W"), ("U32", "S32"), ("", ".HI"))}
_ARITY = {**_ARITHMETIC, "NOP": 0, "LOP3.LUT": 6, "BREV": 2, "PRMT": 4, **dict.fromkeys(_SHIFTS, 4)}
_FIXED = {("IADD", 1): "PT", ("LOP3.LUT", 5): "!PT"}
_FIELDS = {"LOP3.LUT": (4, 255), "PRMT": (2, 65535), **dict.fromkeys(_SHIFTS, (2, 63))}
_IMMEDIATE = re.compile(r"-?(?:0x[0-9a-fA-F]{1,8}|[0-9]{1,10})")
_IMM_POSITIONS = {"MOV32I": (1,), "IADD": (3,), "IADD3": (2,), "IMAD": (2, 3), "LOP3.LUT": (2,)}
# A monomial is a sorted tuple of vreg names. The empty tuple is 1.
Polynomial = dict[tuple[str, ...], int]


def _combine(terms) -> Polynomial:
    result = {}
    for factors, coeff in terms:
        if len(factors) > 16:
            raise SequenceError("polynomial degree exceeds 16")
        n = (result.get(factors, 0) + coeff) & _MASK
        if n:
            result[factors] = n
        else:
            result.pop(factors, None)
        if len(result) > 128:
            raise SequenceError("polynomial exceeds 128 terms")
    return result


def _add(*args):
    return _combine(term for value in args for term in value.items())


def _mul(a, b):
    return _combine((tuple(sorted(x + y)), u * v)
                    for x, u in a.items() for y, v in b.items())


def _evaluate(poly, values):
    result = 0
    for factors, coeff in poly.items():
        for v in factors:
            coeff = (coeff * values[v]) & _MASK
        result += coeff
    return result & _MASK


def _counterexample(before, after, uses):
    names = sorted(set(uses))
    for args in product((0, 1, 2, _MASK, 1 << 31), repeat=len(names)):
        values = dict(zip(names, args))
        expected, actual = _evaluate(before, values), _evaluate(after, values)
        if expected != actual:
            return {"inputs": values, "expected": expected, "actual": actual}
    return None


@dataclass(frozen=True)
class _Operation:
    opcode: str
    dest: str
    sources: tuple[str | int, ...]
    field: int | None = None  # immediate LUT, shift amount or byte selector


def _integer(arg):
    if not _IMMEDIATE.fullmatch(arg):
        raise SequenceError(f"expected an integer literal, got {arg!r}")
    return int(arg, 16 if "0x" in arg else 10)


def _parse(text, uses, scratch, *, output):
    if not isinstance(text, str) or not text.strip():
        raise SequenceError("sass must contain a nonempty integer sequence")
    lines = text.strip().removesuffix(";").split(";")
    if len(lines) > 16:
        raise SequenceError("at most 16 instructions per sequence")
    # Keep the editor's original input indices for the proof. Insert private
    # definitions before the uses only in the rendered virtual template.
    dests = {f"$t{n}": f"${n + int(output)}" for n in range(scratch)}
    if output:
        dests["$0"] = "$0"
    printed = {"RZ": "RZ"}
    for n, _ in enumerate(uses, start=int(output)):
        printed[f"${n}"] = f"${n + scratch}"
    defined = set(printed)
    printed.update(dests)
    rendered, ops = [], []
    for line in lines:
        tokens = line.strip().split(None, 1)
        opcode = tokens[0] if tokens else ""
        args = [x.strip() for x in tokens[1].split(",")] if len(tokens) == 2 else []
        if opcode not in _ARITY or len(args) != _ARITY[opcode]:
            raise SequenceError(f"unsupported instruction or operand count: {line!r}")
        if opcode == "NOP":
            rendered.append("NOP")
            continue
        if args[0] not in dests:
            raise SequenceError(f"write outside result and private scratch: {args[0]!r}")
        operands, sources = [printed[args[0]]], []
        position, maximum = _FIELDS.get(opcode, (None, None))
        field, seen_imm = None, False
        for n, arg in enumerate(args[1:], start=1):
            if (fixed := _FIXED.get((opcode, n))) is not None:
                if arg != fixed:
                    raise SequenceError(f"{opcode} operand {n} must be {fixed}")
                operands.append(fixed)
                continue
            if n == position:
                field = 0 if opcode in _SHIFTS and arg == "RZ" else _integer(arg)
                if not 0 <= field <= maximum:
                    raise SequenceError(f"{opcode} operand {n} outside 0..{maximum}")
                operands.append(hex(field))
                continue
            if n in _IMM_POSITIONS.get(opcode, ()) and _IMMEDIATE.fullmatch(arg):
                if seen_imm:
                    raise SequenceError(f"{opcode} can encode only one integer source literal")
                seen_imm = True
                imm = _integer(arg)
                if not -(1 << 31) <= imm <= _MASK:
                    raise SequenceError(f"immediate outside the supported range: {arg}")
                sources.append(imm & _MASK)
                operands.append(hex(imm & _MASK))
                continue
            if opcode == "MOV32I":
                raise SequenceError(f"invalid i32 immediate: {arg!r}")
            neg = arg.startswith("-") and ((opcode == "IADD3" and n == 2)
                                           or (opcode == "IADD" and n == 3))
            key = arg[1:] if neg else arg
            if key not in defined:
                raise SequenceError(f"undefined or unsupported source: {arg!r}")
            operands.append(("-" if neg else "") + printed[key])
            sources.append(arg)
        defined.add(args[0])
        ops.append(_Operation(opcode, args[0], tuple(sources), field))
        rendered.append(opcode + " " + ", ".join(operands))
    if dests.keys() - defined:
        raise SequenceError(f"undefined outputs: {sorted(dests.keys() - defined)}")
    return "; ".join(rendered), tuple(ops)


def _polynomial_op(op):
    return op.opcode in _ARITHMETIC or (op.opcode.startswith("SHF.L.") and not op.opcode.endswith(".HI"))


def _polynomial(ops, uses):
    env = {f"${n}": {(v,): 1} for n, v in enumerate(uses, 1)}
    env["RZ"] = {}

    def read(source):
        if isinstance(source, int):
            return {(): source} if source else {}
        if source.startswith("-"):
            return _mul({(): _MASK}, env[source[1:]])
        return env[source]

    for op in ops:
        values = [read(arg) for arg in op.sources]
        if op.opcode == "IMAD":
            env[op.dest] = _add(_mul(values[0], values[1]), values[2])
        elif op.opcode.startswith("SHF.L."):
            # The low word of {C,A} << k is A * 2**k mod 2**32. The
            # high input never contributes, even for a clamped count of 32.
            count = op.field & 31 if ".W." in op.opcode else min(op.field, 32)
            env[op.dest] = _mul(values[0], {(): 1 << count})
        else:
            env[op.dest] = _add(*values)
    return env["$0"]


def _prove(reference, replacement, uses):
    if all(map(_polynomial_op, reference + replacement)):
        expected = _polynomial(reference, uses)
        actual = _polynomial(replacement, uses)
        if expected != actual:
            raise Unproved(_counterexample(expected, actual, uses))
        return dict(proof="equal low 32 bits", terms=[
            {"factors": list(factors), "coefficient": n} for factors, n in sorted(actual.items())])

    from .editor_bits import ProofLimit, compare
    try:
        count, witness = compare(reference, replacement, uses)
    except ProofLimit as error:
        raise Unproved(None, reason=str(error)) from error
    if witness is not None:
        raise Unproved(witness)
    return dict(proof="identical 32-bit decision diagrams", nodes=count)


def scratch_names(site, regs, edit):
    if not isinstance(site, str) or not re.fullmatch(r"[a-zA-Z_][.a-zA-Z_0-9-]{0,95}", site):
        raise SequenceError("expected an instruction ID using letters, digits, '.', '-' or '_'")
    count = edit.get("temps", 0)
    if type(count) is not int or not 0 <= count <= 8:
        raise SequenceError("temps must be an integer in 0..8")
    scratch = tuple(f"{site}.tmp{n}" for n in range(count))
    if regs.keys() & set(scratch):
        raise SequenceError(f"{site}: scratch name collides with an existing vreg")
    return scratch


def reference_text(inst, names):
    """Re-express one verified scalar instruction using a region's operands."""
    text, _ = _parse(inst.text, inst.uses, 0, output=True)
    mapped = [names[v] for v in inst.defs + inst.uses]
    return re.sub(r"\$(\d+)", lambda m: mapped[int(m[1])], text)


def expression(reference, uses, temps):
    """Return parsed operations and, when feasible, low-word coefficients."""
    _, ops = _parse(reference, uses, temps, output=True)
    return ops, _polynomial(ops, uses) if all(map(_polynomial_op, ops)) else None


def replacement(original, reference, reference_temps, uses, scratch, edit):
    """Verify one observable output and construct its selected template."""
    _, expected = _parse(reference, uses, reference_temps, output=True)
    body, actual = _parse(edit["sass"], uses, len(scratch), output=True)
    proof = _prove(expected, actual, uses)
    # Only a single operation without scratch may overwrite a dying input.
    early = original.early or bool(scratch) or ";" in body
    inst = replace(original, text=body, defs=original.defs + scratch, uses=uses, alternatives=(),
                   early=early, copy=False, remat=False, literal=None, word_copies=())
    return inst, proof


def sequence(original: Inst, regs, edit):
    """Build either a private insert or a verified replacement of original."""
    site = edit["id"]
    scratch = scratch_names(site, regs, edit)
    proof = {"op": edit["op"], "scratch": list(scratch)}
    if edit["op"] == "insert":
        requested = edit.get("uses", [])
        if not isinstance(requested, list) or any(v not in original.uses for v in requested):
            raise SequenceError("insert may only read declared inputs of the anchor")
        uses = tuple(requested)
        if any(regs[v] != Reg() for v in uses):
            raise SequenceError("insert only accepts scalar GPR inputs")
        body, _ = _parse(edit["sass"], uses, len(scratch), output=False)
        inst = Inst(site, body, scratch, uses, effect="inline", early=True, origin="agent insert")
        proof.update(before=original.id, proof="private scratch only")
    else:
        if (original.effect != "pure" or original.ties or len(original.defs) != 1
                or original.defs[0] in original.uses or len(original.uses) > 3
                or any(regs[v] != Reg() for v in original.defs + original.uses)):
            raise SequenceError("rewrite needs a pure scalar i32 result and at most three inputs")
        inst, result = replacement(original, original.text, 0, original.uses, scratch, edit)
        proof.update(result)
    return inst, proof
