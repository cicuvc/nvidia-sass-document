"""Type- and effect-check straight-line LLVM inline SASS before allocation."""
from __future__ import annotations

import re

import assembler

from .constraints import word
from .model import Inst
from .render import OPERAND, substitute


def _template(mi):
    # InlineAsm uses the absolute ordinal including immediate constraints.
    # Inst numbers only allocatable operands, definitions first.
    immediates = dict(mi.get("immediates", ()))
    outputs = len(mi["defs"])
    scratch = {word: outputs + i for i, (word, _) in enumerate(mi.get("clobbers", ()))}

    def renumber(m):
        index = int(m[1] or m[2])
        if index in immediates:
            if m[3] is not None:
                raise ValueError("an immediate does not have register words")
            return hex(immediates[index])
        new = index - sum(i < index for i in immediates)
        if new >= outputs + len(mi["uses"]):
            raise ValueError(f"inline SASS has no operand {index}")
        if new >= outputs:
            new += len(scratch)
        return f"${{{new}:{m[3]}}}" if m[3] is not None else f"${new}"

    def temporary(m):
        word = m[0].upper()
        if word not in scratch:
            raise ValueError(f"undeclared physical register {word} in inline SASS")
        return f"${scratch[word]}"

    text = re.sub(r"//[^\n]*", "", mi["asm"])
    if "#" in text or "/*" in text or re.search(r";\s*\[", text):
        raise ValueError("directives, labels and explicit control codes are not inline operands")
    text = OPERAND.sub(renumber, text)
    text = re.sub(r"\b(?:U?[RP]|B|SB)\d+\b", temporary, text, flags=re.I)
    lines = [" ".join(line.split()) for line in text.split(";") if line.strip()]
    return "; ".join(lines) or "NOP"


def _validate(inst, regs, clobbers):
    # Assign disjoint test registers, except for explicit input/output ties.
    # Looking only at final registers could hide an undeclared overwrite when
    # a dead input and a new output happen to get the same physical word.
    tied = {inst.uses[u]: inst.defs[d] for d, u in inst.ties}
    bindings = {name: word(text)[1] for text, name in clobbers}
    cursor = {"R": 0, "P": 0, "UR": 0}
    files = {"R": "GPR", "P": "PRED", "UR": "UGPR"}
    scratch = {(files[regs[name].file], bindings[name]) for _, name in clobbers}
    if len(scratch) != len(clobbers):
        raise ValueError(f"{inst.id}: duplicate clobber in inline SASS")

    def assign(v):
        reg = regs[v]
        if v not in bindings:
            if v in tied:
                bindings[v] = bindings[tied[v]]
            else:
                base = (cursor[reg.file] + reg.width - 1) & -reg.width
                while any((files[reg.file], base + w) in scratch for w in range(reg.width)):
                    base += reg.width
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
    if outputs - written - inputs - scratch:
        raise ValueError(f"{inst.id}: inline SASS leaves output words undefined")


def expand_inline(site, mi, regs):
    from .lower import _copy

    text = _template(mi)
    clobbers = mi.get("clobbers", ())
    defs = tuple(mi["defs"]) + tuple(name for _, name in clobbers)
    uses = list(mi["uses"])
    ties = tuple(map(tuple, mi["ties"]))
    # LLVM folds same-class copies at the end of selection. Restore the
    # destructive input copy here so an SSA value can outlive its tied use.
    for d, u in ties:
        tmp = f"{site}.tie{d}"
        regs[tmp] = regs[defs[d]]
        yield _copy(tmp, tmp, uses[u], regs, origin="inline tied input")
        uses[u] = tmp
    inst = Inst(site, text, defs, tuple(uses), effect="inline", ties=ties,
                early=mi["early"] or ";" in text or bool(clobbers), origin="INLINEASM")
    _validate(inst, regs, clobbers)
    yield inst


def fold_uniform_inputs(kernel):
    """Materialize a single-use immutable input in its requested UR group."""
    from collections import Counter
    from dataclasses import replace

    copies = [i for i in kernel.instructions if i.origin == "inline boundary"
              and i.text.startswith("R2UR ")]
    if not copies:
        return kernel
    counts = Counter(v for i in kernel.instructions for v in i.uses)
    pins = dict(kernel.pins)
    loads = {i.defs[0]: i for i in kernel.instructions if i.remat and not i.uses
             and len(i.defs) == 1 and i.defs[0] not in pins}
    changed, dead = {}, set()
    for copy in copies:
        src, = copy.uses
        if counts[src] != 1 or src not in loads:
            continue
        i = loads[src]
        op = i.origin.partition(" ")[0]
        if op in ("LDC", "LDC64"):
            text = i.text.replace("LDC", "LDCU", 1)
        elif op in ("MOV32I", "MOV64I"):
            text = i.text.replace("MOV32I", "UMOV")
        else:
            continue
        # Keep the short fixed lifetime, especially if several regions
        # reuse the same physical UR for different arguments.
        changed[copy.id] = replace(copy, text=text, uses=())
        dead.add(src)
    if not dead:
        return kernel
    blocks = tuple(replace(b, instructions=tuple(changed.get(i.id, i) for i in b.instructions
                                                  if not dead.intersection(i.defs)))
                   for b in kernel.blocks)
    return replace(kernel, blocks=blocks,
                   regs={v: r for v, r in kernel.regs.items() if v not in dead})
