"""Resolve numbered virtual operands only after allocation and expansion."""
from __future__ import annotations

import re

from .model import Inst, Kernel, Reg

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


def render(kernel: Kernel, bindings: dict[str, int], *, frame_size: int = 0):
    """Return one physical SASS program and the origin ID for each issue slot."""
    if not IDENT.fullmatch(kernel.name):
        raise ValueError(f"invalid assembler kernel name {kernel.name!r}")
    params = ", ".join(f"{name}<{size}>" for name, size in kernel.params)
    lines = [f"#fn {kernel.name}({params}) {{"]
    ids = []
    if kernel.shared:
        lines.append(f"    #pragma SHARED({kernel.shared})")
    if frame_size:
        lines.append(f"    #pragma FRAME_SIZE({frame_size})")
    for block in kernel.blocks:
        lines.append(f"    #def_label({block.id})")
        for inst in block.instructions:
            if inst.copy and bindings[inst.defs[0]] == bindings[inst.uses[0]]:
                continue
            text = substitute(inst, kernel.regs, bindings)
            for op in text.split(";"):
                if op.strip():
                    lines.append(f"    {op.strip()};")
                    ids.append(inst.id)
    return "\n".join([*lines, "}", ""]), tuple(ids)


def attach_controls(source, machine):
    """Render the scheduler's exact controls, including the opex reuse mask."""
    from assembler.sass_schedule import _bracket

    instructions = iter(machine.instructions)
    return "\n".join(
        line + _bracket(next(instructions).complete_controls())
        if line.endswith(";") else line
        for line in source.split("\n")
    )
