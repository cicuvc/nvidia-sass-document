"""sm_120 zero tuple selection and expansion of uncoalesced PHI copies."""
from __future__ import annotations

from dataclasses import replace

from .model import Inst


_TEMPLATES = {
    2: "CS2R $0, SRZ",
    4: "CS2R {${0:0},${0:1}}, SRZ; CS2R {${0:2},${0:3}}, SRZ",
}


def select_zero(inst: Inst, constants, wide) -> Inst:
    """Recognize the bit pattern before dead literal elimination."""
    if inst.origin == "MOV64I" and wide.get(inst.defs[0]) == 0:
        width = 2
    elif inst.origin in ("PACK2", "PACK4") and all(constants.get(v) == 0 for v in inst.uses):
        width = len(inst.uses)
    else:
        return inst
    return Inst(inst.id, _TEMPLATES[width], inst.defs, origin="ZERO_TUPLE",
                flags=inst.flags, remat=True)


def expand_copies(block, regs, bindings):
    """Keep the original PHI edges through liveness, coloring and copy elision.

    Only a local, unconditional seed is proof. Never infer the value at a
    loop header from just one incoming edge. Recheck the actual template
    after edits and pressure rewrites. A retained issue site loses its
    copy flag and keeps its requested operands.
    """
    zeros = {}
    for inst in block.instructions:
        if inst.copy and inst.origin == "PHI" and inst.uses[0] in zeros:
            dst, src = inst.defs[0], inst.uses[0]
            if bindings[dst] != bindings[src]:
                inst = replace(inst, text=zeros[src], copy=False, uses=())
        for dst in inst.defs:
            zeros.pop(dst, None)
        if (inst.origin == "ZERO_TUPLE" and inst.effect == "pure" and not inst.uses
                and len(inst.defs) == 1):
            dst, = inst.defs
            reg = regs[dst]
            if reg.file == "R" and inst.text == _TEMPLATES.get(reg.width):
                zeros[dst] = inst.text
        yield inst
