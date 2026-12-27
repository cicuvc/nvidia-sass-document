"""Checked SASS snippets for a small, side-effect-free integer subset.

Only the canonical instructions produced here are handed to the assembler.
Equality of formal polynomials modulo 2**32 suffices to prove equality of
all low-word results. A failed equality test can be inconclusive.
"""
from __future__ import annotations

from dataclasses import replace
from itertools import product
import re

from .model import Inst, Reg


class SequenceError(ValueError):
    pass


class Unproved(SequenceError):
    def __init__(self, witness):
        self.witness = witness
        super().__init__("different i32 result" if witness else "cannot prove equal i32 results")


_MASK = (1 << 32) - 1
_ARITY = {"NOP": 0, "MOV": 2, "MOV32I": 2, "IADD": 4, "IADD3": 4, "IMAD": 4}
_IMMEDIATE = re.compile(r"-?(?:0x[0-9a-fA-F]{1,8}|[0-9]{1,10})")
_IMM_POSITIONS = {"MOV32I": (1,), "IADD": (3,), "IADD3": (2,), "IMAD": (2, 3)}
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


def _interpret(text, uses, scratch, *, output):
    if not isinstance(text, str) or not text.strip():
        raise SequenceError("sass must contain a nonempty arithmetic sequence")
    lines = text.strip().removesuffix(";").split(";")
    if len(lines) > 16:
        raise SequenceError("at most 16 instructions per sequence")
    # Preserve original $0.. indices. Insert private definitions in front
    # of the uses only when rendering the selected Inst for allocation.
    dests = {f"$t{n}": f"${n + int(output)}" for n in range(scratch)}
    if output:
        dests["$0"] = "$0"
    printed, env = dict(dests), {"RZ": {}}
    printed["RZ"] = "RZ"
    for n, v in enumerate(uses, start=int(output)):
        printed[f"${n}"] = f"${n + scratch}"
        env[f"${n}"] = {(v,): 1}

    rendered = []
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
        operands = [printed[args[0]]]
        values = []
        seen_imm = False
        for n, arg in enumerate(args[1:], start=1):
            if opcode == "IADD" and n == 1:
                if arg != "PT":
                    raise SequenceError("IADD must discard the carry with PT")
                operands.append("PT")
                continue
            if n in _IMM_POSITIONS.get(opcode, ()) and _IMMEDIATE.fullmatch(arg):
                if seen_imm:
                    raise SequenceError(f"{opcode} can encode only one integer literal")
                seen_imm = True
                imm = int(arg, 16 if "0x" in arg else 10)
                if not -(1 << 31) <= imm <= _MASK:
                    raise SequenceError(f"immediate outside the supported range: {arg}")
                imm &= _MASK
                operands.append(hex(imm))
                values.append({(): imm} if imm else {})
                continue
            if opcode == "MOV32I":
                raise SequenceError(f"invalid i32 immediate: {arg!r}")
            neg = arg.startswith("-") and ((opcode == "IADD3" and n == 2)
                                           or (opcode == "IADD" and n == 3))
            key = arg[1:] if neg else arg
            if key not in env:
                raise SequenceError(f"undefined or unsupported source: {arg!r}")
            operands.append(("-" if neg else "") + printed[key])
            values.append(_mul({(): _MASK}, env[key]) if neg else env[key])
        if opcode == "IMAD":
            value = _add(_mul(values[0], values[1]), values[2])
        else:
            value = _add(*values)
        env[args[0]] = value
        rendered.append(opcode + " " + ", ".join(operands))
    if dests.keys() - env.keys():
        raise SequenceError(f"undefined outputs: {sorted(dests.keys() - env.keys())}")
    return "; ".join(rendered), env.get("$0") if output else None


def sequence(original: Inst, regs, edit):
    """Build either a private insert or a verified replacement of original."""
    site = edit["id"]
    if not isinstance(site, str) or not re.fullmatch(r"[a-zA-Z_][.a-zA-Z_0-9-]{0,95}", site):
        raise SequenceError("expected an instruction ID using letters, digits, '.', '-' or '_'")
    count = edit.get("temps", 0)
    if type(count) is not int or not 0 <= count <= 8:
        raise SequenceError("temps must be an integer in 0..8")
    scratch = tuple(f"{site}.tmp{n}" for n in range(count))
    if regs.keys() & set(scratch):
        raise SequenceError(f"{site}: scratch name collides with an existing vreg")
    proof = {"op": edit["op"], "scratch": list(scratch)}
    if edit["op"] == "insert":
        requested = edit.get("uses", [])
        if not isinstance(requested, list) or any(v not in original.uses for v in requested):
            raise SequenceError("insert may only read declared inputs of the anchor")
        uses = tuple(requested)
        if any(regs[v] != Reg() for v in uses):
            raise SequenceError("insert only accepts scalar GPR inputs")
        body, _ = _interpret(edit["sass"], uses, count, output=False)
        inst = Inst(site, body, scratch, uses, effect="inline", early=True, origin="agent insert")
        proof.update(before=original.id, proof="private scratch only")
    else:
        if (original.effect != "pure" or original.ties or len(original.defs) != 1
                or original.defs[0] in original.uses or len(original.uses) > 3
                or any(regs[v] != Reg() for v in original.defs + original.uses)):
            raise SequenceError("rewrite needs a pure scalar i32 result and at most three inputs")
        _, expected = _interpret(original.text, original.uses, 0, output=True)
        body, actual = _interpret(edit["sass"], original.uses, count, output=True)
        if expected != actual:
            raise Unproved(_counterexample(expected, actual, original.uses))
        inst = replace(original, text=body, defs=original.defs + scratch, alternatives=(),
                       early=True, copy=False, remat=False, word_copies=())
        proof.update(proof="equal low 32 bits", terms=[
            {"factors": list(factors), "coefficient": n} for factors, n in sorted(actual.items())])
    return inst, proof
