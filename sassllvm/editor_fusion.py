"""Suggest compact SASS forms for small integer producer/consumer regions.

Suggestions never bypass rewrite_region. A candidate still needs an exact
equality check, a legal allocation, a verified schedule and an encoding.
"""
from __future__ import annotations

from collections import deque
from itertools import product

from .editor_bits import BitVectors
from .editor_edits import change, locate
from .editor_regions import region
from .editor_sequences import expression
from .ordering import OrderError, fixed_dependencies, shared_words


_MASK = (1 << 32) - 1
_MAX_REGIONS = 32


def _arithmetic(poly, names):
    """Recognize a product plus a register or literal, or up to three addends."""
    constant = poly.get((), 0)
    linear = [(names[k[0]], n) for k, n in poly.items() if len(k) == 1]
    products = [(k, n) for k, n in poly.items() if len(k) > 1]
    if products:
        factors, coefficient = products[0]
        if len(products) != 1 or coefficient != 1 or len(factors) != 2:
            return
        if not linear:
            addend = hex(constant) if constant else "RZ"
        elif len(linear) == 1 and linear[0][1] == 1 and not constant:
            addend = linear[0][0]
        else:
            return
        a, b = (names[v] for v in factors)
        yield f"IMAD $0,{a},{b},{addend}"
        if a != b:
            yield f"IMAD $0,{b},{a},{addend}"
        return
    if not linear:
        yield f"MOV32I $0,{constant:#x}"
        return
    if not constant and len(linear) <= 2:
        for source, factor in linear:
            others = [(v, n) for v, n in linear if v != source]
            if factor in (1, _MASK) or (others and others[0][1] != 1):
                continue
            c = others[0][0] if others else "RZ"
            yield f"IMAD $0,{source},{factor:#x},{c}"
            if not others and factor.bit_count() == 1:
                yield f"SHF.L.U32 $0,{source},{factor.bit_length() - 1},RZ"
    plus, minus = [], []
    for source, n in linear:
        if n == _MASK:
            minus.append(source)
        elif n <= 3:
            plus.extend([source] * n)
        else:
            return
    if len(minus) > 1 or (minus and constant):
        return
    if minus or constant:
        middle = "-" + minus[0] if minus else hex(constant)
        if len(plus) <= 1:
            yield f"IADD $0,PT,{plus[0] if plus else 'RZ'},{middle}"
        elif len(plus) == 2:
            yield f"IADD3 $0,{plus[0]},{middle},{plus[1]}"
    elif len(plus) == 1:
        yield f"MOV $0,{plus[0]}"
    elif len(plus) == 2:
        yield f"IADD $0,PT,{plus[0]},{plus[1]}"
    elif len(plus) == 3:
        yield f"IADD3 $0,{','.join(plus)}"


def _lookup(diagram, result, inputs, names):
    """Recognize one LUT for all bits, or two selected by an immediate mask."""
    width = len(inputs)
    if not 1 <= width <= 3 or not diagram.bitwise(result):
        return
    outputs = [diagram.evaluate(result, dict(zip(inputs, words, strict=True)))
               for words in product((0, _MASK), repeat=width)]
    tables = [sum(((value >> bit) & 1) << k for k, value in enumerate(outputs)) for bit in range(32)]
    choices = list(dict.fromkeys(tables))
    if len(choices) == 1:
        # Unused inputs can take either value without affecting the result.
        lut = sum(((choices[0] >> (i >> (3 - width))) & 1) << i for i in range(8))
        operands = [names[v] for v in inputs] + ["RZ"] * (3 - width)
    elif len(choices) == 2 and width <= 2:
        # Source B is the immediate mask. Place variable inputs in A and C.
        mask = sum((table == choices[1]) << n for n, table in enumerate(tables))
        lut = 0
        for i in range(8):
            table = choices[(i >> 1) & 1]
            row = (i >> 2) if width == 1 else ((i >> 2) * 2 + (i & 1))
            lut |= ((table >> row) & 1) << i
        operands = [names[inputs[0]], hex(mask), names[inputs[1]] if width == 2 else "RZ"]
    else:
        return
    yield f"LOP3.LUT $0,{','.join(operands)},{lut:#x},!PT"


def _permutation(result, words):
    """Match exact byte copies and byte sign extensions from two source words."""
    sources = {"RZ": (0,) * 32, **words}
    for a, b in product(words, sources):
        source = sources[a] + sources[b]
        indices = {}
        for i in range(8):
            byte = source[8 * i:8 * i + 8]
            indices.setdefault(byte, i)
            indices.setdefault((byte[7],) * 8, i + 8)
        selector = 0
        for i in range(4):
            output = result[8 * i:8 * i + 8]
            if output not in indices:
                break
            selector |= indices[output] << (4 * i)
        else:
            yield f"PRMT $0,{a},{selector:#x},{b}"
            return


def _bit_forms(ops, inputs, names):
    diagram = BitVectors(inputs)
    result = diagram.execute(ops, inputs)
    if all(n < 2 for n in result):
        yield f"MOV32I $0,{diagram.evaluate(result, {}):#x}"
        return
    words = {names[v]: tuple(diagram.words[v]) for v in inputs}
    for a, word in words.items():
        if word == result:
            yield f"MOV $0,{a}"
            return
        if word[::-1] == result:
            yield f"BREV $0,{a}"
            return
    yield from _lookup(diagram, result, inputs, names)
    yield from _permutation(result, words)
    for a, x in words.items():
        for k in range(1, 32):
            if result == (0,) * k + x[:-k]:
                yield f"SHF.L.U32 $0,{a},{k},RZ"
            if result == x[k:] + (0,) * k:
                yield f"SHF.R.U32.HI $0,RZ,{k},{a}"
            if result == x[k:] + (x[31],) * k:
                yield f"SHF.R.S32.HI $0,RZ,{k},{a}"
            for b, y in words.items():
                if result == x[k:] + y[:k]:
                    yield f"SHF.R.W.U32 $0,{a},{k},{b}"


def _forms(span):
    ops, poly = expression(span.reference, span.inputs, len(span.internal))
    names = {v: f"${i}" for i, v in enumerate(span.inputs, 1)}
    if poly is not None:
        yield from _arithmetic(poly, names)
    else:
        yield from _bit_forms(ops, span.inputs, names)


def _groups(block, target, depth, stats):
    """Enumerate small connected producer sets, nearest producers first."""
    writers, parents = {}, []
    for index, inst in enumerate(block.instructions[:target + 1]):
        parents.append({writers[v] for v in inst.uses if v in writers})
        # A load, predicate tuple, or tied update can feed a replacement
        # as a boundary input. It cannot be removed by scalar fusion.
        if inst.effect == "pure" and not inst.ties and len(inst.defs) == 1:
            writers[inst.defs[0]] = index
        else:
            for name in inst.defs:
                writers.pop(name, None)
    root = frozenset({target})
    queue, seen = deque([root]), {root}
    while queue:
        group = queue.popleft()
        if len(group) > 1:
            yield sorted(group)
        if len(group) >= depth:
            continue
        before = set().union(*(parents[i] for i in group)) - group
        for parent in sorted(before, reverse=True):
            candidate = group | {parent}
            if candidate in seen:
                continue
            if len(seen) > _MAX_REGIONS:
                stats["truncated"] = True
                break
            queue.append(candidate)
            seen.add(candidate)


def fusion_edits(plan, initial, catalog, site, depth, stats):
    """Use ordinary moves for noncontiguous producers and preserve fixed words."""
    block, target = locate(plan.kernel, site)
    clobbers = plan.clobbers
    fixed = shared_words(plan.kernel, plan.pins, clobbers=clobbers)
    edges = fixed_dependencies(block, fixed, clobbers=clobbers)
    stats.update(examined=0, matched=0, truncated=False, skipped=[])
    for indices in _groups(block, target, depth, stats):
        stats["examined"] += 1
        ids = [block.instructions[i].id for i in indices]
        moves = []
        try:
            adjusted = plan
            if indices[-1] - indices[0] + 1 != len(indices):
                moves = [{"op": "move", "id": name, "before": site} for name in ids[:-1]]
                adjusted = change(plan, initial, catalog, moves)
                moved, _ = locate(adjusted.kernel, site)
                position = {i.id: n for n, i in enumerate(moved.instructions)}
                for edge in edges:
                    if position[edge.before] >= position[edge.after]:
                        raise OrderError(edge)
            span = region(adjusted, ids)
            proposals = list(dict.fromkeys(_forms(span)))
        except ValueError as error:
            if len(stats["skipped"]) < 8:
                stats["skipped"].append({"ids": ids, "reason": str(error)})
            continue
        if proposals:
            stats["matched"] += 1
        for body in proposals:
            yield [*moves, {"op": "rewrite_region", "ids": ids, "uses": list(span.inputs),
                            "temps": 0, "sass": body}]
