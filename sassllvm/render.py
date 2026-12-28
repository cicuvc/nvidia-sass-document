"""Resolve numbered virtual operands only after allocation and expansion."""
from __future__ import annotations

import re

from .model import Inst, Kernel, Reg
from .zero_pairs import expand_copies

# $0 or ${0} names the entire operand. ${0:1} selects its second word.
OPERAND = re.compile(r"\$(?:(\d+)|\{(\d+)(?::(\d+))?\})")
IDENT = re.compile(r"[A-Za-z_]\w*", re.ASCII)


def physical(reg: Reg, base: int, word: int | None = None) -> str:
    if word is not None:
        if not 0 <= word < reg.width:
            raise ValueError(f"word {word} outside {reg.file} x {reg.width}")
        return f"{reg.file}{base + word}"
    if reg.width == 1:
        return f"{reg.file}{base}"
    return "{" + ",".join(f"{reg.file}{base + w}" for w in range(reg.width)) + "}"


def substitute(inst: Inst, regs: dict[str, Reg], bindings: dict[str, int]) -> str:
    operands = inst.defs + inst.uses

    def replace(match):
        index = int(match[1] or match[2])
        if index >= len(operands):
            raise ValueError(f"{inst.id}: no operand {index}")
        name = operands[index]
        word = int(match[3]) if match[3] is not None else None
        return physical(regs[name], bindings[name], word)

    text = OPERAND.sub(replace, inst.text)
    if "$" in text:
        raise ValueError(f"{inst.id}: invalid operand in {inst.text!r}")
    return text


def word_moves(inst: Inst, regs: dict[str, Reg]):
    """Validate a pure PACK or WORD and return its word pairs in issue order."""
    if not inst.word_copies:
        return ()
    parts = [s.strip() for s in inst.text.split(";") if s.strip()]
    error = f"{inst.id}: invalid word-copy template"
    if (inst.effect != "pure" or inst.copy or inst.ties or len(inst.defs) != 1
            or len(parts) != len(inst.word_copies)):
        raise ValueError(error)
    dst = inst.defs[0]
    width = regs[dst].width
    if regs[dst].file != "R" or (width > 1 and not inst.early):
        raise ValueError(error)

    def operand(text, index, lane, size):
        m = OPERAND.fullmatch(text)
        if not m or int(m[1] or m[2]) != index:
            return False
        if m[3] is None:
            return lane == 0 and size == 1
        return 0 <= lane < size and int(m[3]) == lane

    moves = []
    for part, hint in zip(parts, inst.word_copies, strict=True):
        if not isinstance(hint, tuple) or len(hint) != 4 or any(type(x) is not int for x in hint):
            raise ValueError(error)
        d, dw, u, uw = hint
        if d != 0 or not 0 <= u < len(inst.uses):
            raise ValueError(error)
        src = inst.uses[u]
        size = regs[src].width
        m = re.fullmatch(r"MOV\s+([^,\s]+)\s*,\s*(\S+)", part, re.I)
        if (not m or regs[src].file != "R" or (width == 1) == (size == 1)
                or not operand(m[1], 0, dw, width) or not operand(m[2], 1 + u, uw, size)):
            raise ValueError(error)
        moves.append((dst, dw, src, uw))
    if sorted(dw for _, dw, _, _ in moves) != list(range(width)):
        raise ValueError(error)
    return tuple(moves)


def coalesced_parts(inst: Inst, regs, bindings) -> tuple[int, ...]:
    """Only omit identities. A remaining MOV must still read the original source."""
    removed, written = [], set()
    for part, (dst, dw, src, uw) in enumerate(word_moves(inst, regs)):
        d, s = bindings[dst] + dw, bindings[src] + uw
        if s in written:
            raise ValueError(f"{inst.id}: earlier word copy overwrites R{s}")
        if d == s:
            removed.append(part)
        else:
            written.add(d)
    return tuple(removed)


def render(kernel: Kernel, bindings: dict[str, int], *, frame_size: int = 0):
    """Return one physical SASS program and the origin ID for each issue slot."""
    if not IDENT.fullmatch(kernel.name):
        raise ValueError(f"invalid assembler kernel name {kernel.name!r}")
    params = ", ".join(f"{name}<{size}>" for name, size in kernel.params)
    lines = [f"#fn {kernel.name}({params}) {{"]
    ids = []
    if kernel.shared:
        lines.append(f"    #pragma SHARED({kernel.shared})")
    if kernel.constant3:
        lines.append(f"    #pragma CONSTANT3(0x{kernel.constant3})")
    if frame_size:
        lines.append(f"    #pragma FRAME_SIZE({frame_size})")
    for block in kernel.blocks:
        lines.append(f"    #def_label({block.id})")
        for inst in expand_copies(block, kernel.regs, bindings):
            if inst.copy and bindings[inst.defs[0]] == bindings[inst.uses[0]]:
                continue
            text = substitute(inst, kernel.regs, bindings)
            skip = coalesced_parts(inst, kernel.regs, bindings) if inst.word_copies else ()
            for part, op in enumerate(s.strip() for s in text.split(";") if s.strip()):
                if part not in skip:
                    lines.append(f"    {op};")
                    ids.append(inst.id)
    return "\n".join([*lines, "}", ""]), tuple(ids)


def attach_controls(source, machine):
    """Render the scheduler's exact controls, including the opex reuse mask."""
    from assembler.sass_schedule import _bracket

    def attach(line, inst):
        # The stream allocator may move a DEPBAR threshold selector
        # together with all of its LDGDEPBAR claims.
        if inst.mnemonic == "DEPBAR" and "sbidx" in inst.slots:
            line = re.sub(r"\bSB[0-5]\b", f"SB{inst.slots['sbidx']}", line, count=1, flags=re.I)
        return line + _bracket(inst.complete_controls())

    instructions = iter(machine.instructions)
    return "\n".join(attach(line, next(instructions)) if line.endswith(";") else line
                     for line in source.split("\n"))
