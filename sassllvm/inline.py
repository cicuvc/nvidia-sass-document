"""Type- and effect-check straight-line LLVM inline SASS before allocation."""
from __future__ import annotations

import re

import assembler

from .model import Inst
from .render import OPERAND, substitute


def _template(mi):
    # InlineAsm uses the absolute ordinal including immediate constraints.
    # Inst numbers only allocatable operands, definitions first.
    immediates = dict(mi.get("immediates", ()))

    def renumber(m):
        index = int(m[1] or m[2])
        if index in immediates:
            if m[3] is not None:
                raise ValueError("an immediate does not have register words")
            return hex(immediates[index])
        new = index - sum(i < index for i in immediates)
        return f"${{{new}:{m[3]}}}" if m[3] is not None else f"${new}"

    text = re.sub(r"//[^\n]*", "", mi["asm"])
    if re.search(r"\b(?:U?[RP]|B|SB)\d+\b", text, re.I):
        raise ValueError("use numbered operands instead of literal physical registers")
    if "#" in text or "/*" in text or re.search(r";\s*\[", text):
        raise ValueError("directives, labels and explicit control codes are not inline operands")
    text = OPERAND.sub(renumber, text)
    lines = [" ".join(line.split()) for line in text.split(";") if line.strip()]
    return "; ".join(lines) or "NOP"


def _validate(inst, regs):
    # Assign disjoint test registers, except for explicit input/output ties.
    # Looking only at final registers could hide an undeclared overwrite when
    # a dead input and a new output happen to get the same physical word.
    tied = {inst.uses[u]: inst.defs[d] for d, u in inst.ties}
    bindings = {}
    cursor = {"R": 0, "P": 0}
    files = {"R": "GPR", "P": "PRED"}

    def assign(v):
        reg = regs[v]
        if v not in bindings:
            if v in tied:
                bindings[v] = bindings[tied[v]]
            else:
                base = (cursor[reg.file] + reg.width - 1) & -reg.width
                cursor[reg.file] = base + reg.width
                bindings[v] = base
        return {(files[reg.file], bindings[v] + w) for w in range(reg.width)}

    outputs = set().union(*(assign(v) for v in inst.defs))
    inputs = set().union(*(assign(v) for v in inst.uses))
    body = substitute(inst, regs, bindings)
    try:
        machine = assembler.import_sass(body + ";")
    except (SyntaxError, assembler.MatchError) as error:
        raise ValueError(f"{inst.id}: invalid inline SASS: {error}") from error
    if len(machine.instructions) != body.count(";") + 1:
        raise ValueError(f"{inst.id}: inline SASS must contain only instructions")
    written = set()
    for op in machine.instructions:
        if op.missing or any(e["kind"] != "next" for e in op.description["flow"]):
            raise ValueError(f"{inst.id}: expected explicit, straight-line inline SASS")
        reads = {word for word in op.reads if word[0] != "SPECIAL"}
        if reads - written - inputs:
            raise ValueError(f"{inst.id}: inline SASS reads an undefined operand")
        if op.writes.keys() - outputs:
            raise ValueError(f"{inst.id}: inline SASS writes outside the output constraints")
        if op.exec.literal is True:
            written.update(op.writes.keys() - op.partial)
    if outputs - written - inputs:
        raise ValueError(f"{inst.id}: inline SASS leaves output words undefined")


def expand_inline(site, mi, regs):
    from .lower import _copy

    text = _template(mi)
    defs, uses = tuple(mi["defs"]), list(mi["uses"])
    ties = tuple(map(tuple, mi["ties"]))
    # LLVM folds same-class copies at the end of selection. Restore the
    # destructive input copy here so an SSA value can outlive its tied use.
    for d, u in ties:
        tmp = f"{site}.tie{d}"
        regs[tmp] = regs[defs[d]]
        yield _copy(tmp, tmp, uses[u], regs, origin="inline tied input")
        uses[u] = tmp
    inst = Inst(site, text, defs, tuple(uses), effect="inline", ties=ties,
                early=mi["early"] or ";" in text, origin="INLINEASM")
    _validate(inst, regs)
    yield inst
