"""Propose scalar aliases for the individual words of aligned GPR tuples."""

from __future__ import annotations

from .allocation_analysis import AllocationError, tie_roots
from .render import word_moves


def proposals(kernel, pins, limits, forbidden):
    """Yield scalar -> (tuple, lane) proposals, ending with plain coloring.

    A single-definition scalar and a tuple lane related by a pure MOV hold
    the same bits throughout their overlap. Keep this proof block-local.
    Other definitions, ties and reads before definition rule a value out.
    """
    if not any(i.word_copies for i in kernel.instructions):
        yield {}
        return
    tie_roots(kernel)  # validate references before inspecting copy operands
    defined, excluded, candidates = set(), set(), []
    for block in kernel.blocks:
        local = set()
        for inst in block.instructions:
            excluded.update(v for v in inst.uses if v not in local)
            excluded.update(v for v in inst.defs if v in defined)
            for d, u in inst.ties:
                excluded.update((inst.defs[d], inst.uses[u]))
            local.update(inst.defs)
            defined.update(inst.defs)
            if not inst.word_copies:
                continue
            try:
                moves = word_moves(inst, kernel.regs)
            except ValueError as exc:
                raise AllocationError(str(exc)) from exc
            for dst, dw, src, uw in moves:
                if kernel.regs[dst].width > 1:
                    candidates.append((0, src, dst, dw))
                else:
                    candidates.append((1, dst, src, uw))

    # Give assembly of an output vector priority over extraction from an
    # input vector. A scalar can name just one lane of one physical tuple.
    fixed, aliases, packs = pins.copy(), {}, {}
    for kind, scalar, vector, lane in sorted(candidates, key=lambda c: c[0]):
        if scalar in aliases or scalar in excluded or vector in excluded:
            continue
        if scalar in pins:
            base = pins[scalar] - lane
            width = kernel.regs[vector].width
            if (base < 0 or base % width or base + width > limits["R"]
                    or fixed.get(vector, base) != base
                    or forbidden["R"] & (((1 << width) - 1) << base)):
                continue
            fixed[vector] = base
        aliases[scalar] = (vector, lane)
        if kind == 0:
            packs[scalar] = (vector, lane)
    if aliases:
        yield aliases
    if packs and packs != aliases:
        # Extraction can extend the whole input vector across many scalar
        # operations. Release it while still building the output in place.
        yield packs
    yield {}
