"""Prove additional storage sharing for aligned scalar-to-vector packs."""

from collections import defaultdict


def incoming_scalars(kernel, candidates, excluded):
    """Single-use PACK sources defined on the only incoming edge."""
    pending = {s for kind, s, vector, _ in candidates
               if kind == 0 and s in excluded and vector not in excluded}
    if not pending or len(kernel.blocks) < 2:
        return set()
    preds = defaultdict(set)
    defs, uses = defaultdict(list), defaultdict(list)
    for block in kernel.blocks:
        for target in block.successors:
            preds[target].add(block.id)
        for inst in block.instructions:
            for name in inst.defs:
                if name in pending:
                    defs[name].append((block.id, inst))
            for name in inst.uses:
                if name in pending:
                    uses[name].append(block.id)
    allowed = set()
    for v in pending:
        if len(defs[v]) == len(uses[v]) == 1:
            source, op = defs[v][0]
            target = uses[v][0]
            if (source != target and target != kernel.blocks[0].id
                    and preds[target] == {source} and not op.ties
                    and not op.word_copies and not op.copy):
                allowed.add(v)
    return allowed


def in_place(kernel, aliases, packs, pins):
    """Try overwriting old words at their last scalar read before a PACK.

    Both tuples must be complete. All reads of the original tuple must
    be the corresponding WORD operations. Each scalar result must read
    its old word itself, after any other uses of that old word.
    """
    lanes = defaultdict(dict)
    for name, (parent, lane) in aliases.items():
        lanes[parent][name] = lane
    outputs = {parent: fields for parent, fields in lanes.items()
               if fields.keys() <= packs.keys() and len(fields) == kernel.regs[parent].width}
    if not outputs or len(outputs) == len(lanes):
        return

    definitions, reads = {}, defaultdict(list)
    for inst in kernel.instructions:
        for name in inst.defs:
            definitions[name] = inst
        for name in inst.uses:
            reads[name].append(inst)

    def matches(dst, src):
        inputs = lanes[src]
        width = kernel.regs[src].width
        if (kernel.regs[dst].width != width or len(inputs) != width or len(reads[src]) != width
                or src in pins or dst in pins or inputs.keys() & pins.keys()
                or outputs[dst].keys() & pins.keys()):
            return False
        by_lane = {lane: v for v, lane in inputs.items()}
        for v, lane in outputs[dst].items():
            old = by_lane.get(lane)
            op = definitions[v]
            if (old not in op.uses or reads[old][-1] is not op or op.defs != (v,)
                    or op.effect != "pure" or op.early or op.word_copies or op.copy):
                return False
            extract = definitions[old]
            if not extract.word_copies or extract.uses != (src,):
                return False
        return True

    # Keep a single storage root, including all the result scalars.
    # This relation allows overwriting the old value. A whole-value
    # identity copy would instead require equal bits during the overlap.
    result = aliases.copy()
    for dst, fields in outputs.items():
        first = definitions[next(iter(fields))]
        for v in first.uses:
            if v not in aliases:
                continue
            src = aliases[v][0]
            if src not in outputs and matches(dst, src):
                result[dst] = src, 0
                for name, lane in fields.items():
                    result[name] = src, lane
                break
    if result != aliases:
        return result
