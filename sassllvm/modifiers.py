"""Fold exact sign-bit operations into scalar SASS floating sources."""
from __future__ import annotations

from dataclasses import replace
import re

from .model import Kernel

_UNARY = {"FNEG", "DNEG", "FABS", "DABS"}
_CONSUMERS = {
    "FADD", "FSUB", "FFMA", "FMUL", "FMUL_IEEE", "FMUL_FTZ", "FSETP",
    "DADD", "DSUB", "DFMA", "DMUL", "DSETP",
    "MUFU_RSQ", "MUFU_SQRT", "MUFU_RCP", "MUFU_EX2", "MUFU_LG2", "MUFU_TANH",
}
_SOURCE = re.compile(r"(-?)\$(\d+)\b")


def fold_modifiers(kernel: Kernel) -> Kernel:
    """Preserve pins, word selectors, and all uses outside the selected forms."""
    pins = dict(kernel.pins)
    unary = {i.defs[0]: (b.id, i) for b in kernel.blocks for i in b.instructions
             if i.origin.partition(" ")[0] in _UNARY and i.defs[0] not in pins
             and i.uses[0] not in pins}
    if not unary:
        return kernel

    def fold(block, inst):
        if (inst.origin.partition(" ")[0].removesuffix("_MODE") not in _CONSUMERS or inst.alternatives
                or inst.ties or not any(v in unary for v in inst.uses)):
            return inst
        uses = list(inst.uses)

        def source(match):
            n = int(match[2]) - len(inst.defs)
            if n < 0:
                return match[0]
            v = inst.uses[n]
            neg, absolute = bool(match[1]), False
            # Walk from the outside in. abs(-x) discards the inner sign,
            # while -abs(x) must retain the outer sign, including for +/-0.
            while v in unary and unary[v][0] == block:
                _, op = unary[v]
                if op.origin.startswith(("FABS", "DABS")):
                    absolute = True
                elif not absolute:
                    neg = not neg
                v, = op.uses
            uses[n] = v
            ref = "$" + match[2]
            return ("-" if neg else "") + (f"|{ref}|" if absolute else ref)

        text = _SOURCE.sub(source, inst.text)
        return replace(inst, text=text, uses=tuple(uses))

    blocks = [replace(b, instructions=tuple(fold(b.id, i) for i in b.instructions))
              for b in kernel.blocks]
    # A sign operation feeding a store, inline region, PHI or other
    # unsupported form is still needed. Mark its entire remaining chain.
    work = [v for b in blocks for i in b.instructions
            if not i.defs or i.defs[0] not in unary for v in i.uses if v in unary]
    while work:
        if item := unary.pop(work.pop(), None):
            work.extend(item[1].uses)
    if not unary:
        return replace(kernel, blocks=tuple(blocks))
    return replace(kernel, regs={v: r for v, r in kernel.regs.items() if v not in unary},
                   blocks=tuple(replace(b, instructions=tuple(
                       i for i in b.instructions if not i.defs or i.defs[0] not in unary
                   )) for b in blocks))
