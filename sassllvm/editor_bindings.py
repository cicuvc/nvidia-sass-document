"""Lower site-local operand constraints before physical assignment."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace

from .allocation_analysis import LIMITS, tie_roots
from .model import Inst, Kernel
from .render import OPERAND


Bindings = dict[tuple[str, str, int], int]


class OperandError(ValueError):
    def __init__(self, key, code, detail):
        self.site, self.role, self.index = key
        self.code, self.detail = code, detail
        super().__init__(f"{self.site} {self.role}[{self.index}] rejected ({code}): {detail}")


def _copy(site, dst, src, reg, origin):
    if reg.file == "P":
        text = "PLOP3.LUT $0, $1, PT, PT, 0xf0"
    elif reg.file == "UR" and reg.width == 2:
        text = "UMOV.64 $0, $1"
    else:
        op = "UMOV" if reg.file == "UR" else "MOV"
        text = (op + " $0, $1" if reg.width == 1 else
                "; ".join(f"{op} ${{0:{n}}}, ${{1:{n}}}" for n in range(reg.width)))
    # Width and natural alignment are identical on the two sides, so even
    # a multi-issue copy is either disjoint or an exact identity.
    return Inst(site, text, (dst,), (src,), copy=True, origin=origin)


def _target(inst, key, pinned):
    _, role, index = key
    names = inst.uses if role == "use" else inst.defs
    if not 0 <= index < len(names):
        raise OperandError(key, "index", f"instruction has {len(names)} {role} operands")
    if inst.ties:
        raise OperandError(key, "tied", "cannot rebind a tied instruction")
    if inst.effect == "inline" and any(v in pinned for v in inst.defs + inst.uses):
        raise OperandError(key, "fixed-inline", "fixed inline constraints are immutable")
    if set(inst.defs).intersection(inst.uses):
        raise OperandError(key, "partial", "cannot split a read-modify-write")
    if role == "def" and (inst.effect not in ("pure", "load", "inline") or
                          any(op.strip().startswith("@") for op in inst.text.split(";"))):
        raise OperandError(key, "conditional", "need an unconditional fall-through definition")
    ordinal = index + (len(inst.defs) if role == "use" else 0)
    if not any(int(m[1] or m[2]) == ordinal for m in OPERAND.finditer(inst.text)):
        raise OperandError(key, "unused", "selected template does not use that operand")
    return names[index]


def _lower_site(inst, entries, regs, pins, occupied, records, added, copy_pinned):
    uses, defs = list(inst.uses), list(inst.defs)
    inputs, outputs, aliases = [], [], {}
    protected = {}
    early = inst.early or ";" in inst.text
    for key, base in entries:
        site, role, index = key
        v = _target(inst, key, pins)
        reg = regs[v]
        if base % reg.width or base + reg.width > LIMITS[reg.file]:
            raise OperandError(key, "group", f"invalid aligned {reg.file} x {reg.width} at {base}")
        if key in copy_pinned:
            if role != "use" or v not in pins:
                raise OperandError(key, "unpinned", "copy_pinned requires an existing source pin")
            if base == pins[v]:
                raise OperandError(key, "same-base", "copy_pinned requires a different input group")
            protected[v] = pins[v]
        elif v in pins and base != pins[v]:
            raise OperandError(key, "pinned", f"{v} is fixed at {reg.file}{pins[v]}")
        value, copy = v, None
        if v not in pins or key in copy_pinned:
            # All uses of the same word at the same fixed location can
            # share one temporary. Distinct inputs must be live together.
            group = role, v, base
            if group not in aliases:
                name = f".operand.{site}.{role}{index}"
                if name in occupied:
                    raise OperandError(key, "collision", f"generated name {name!r} is already in use")
                occupied.add(name)
                regs[name] = reg
                added.append((name, base))
                aliases[group] = name
                origin = f"operand {role}[{index}] of {site}"
                if role == "use":
                    inputs.append(_copy(name, name, v, reg, origin))
                else:
                    outputs.append(_copy(name, v, name, reg, origin))
            value = copy = aliases[group]
        (uses if role == "use" else defs)[index] = value
        records.append({"id": site, "role": role, "index": index, "reg": v,
                        "file": reg.file, "width": reg.width, "base": base,
                        "value": value, "copy": copy})
        if key in copy_pinned:
            records[-1].update(copy_pinned=True, pinned_base=pins[v])

    # Inputs are read together by the original instruction. Its results
    # are defined together. The allocator therefore sees every boundary
    # copy against all sources still to be read, including other copies.
    # Keep the original pin live through its semantic use even when the
    # last physical read moved into an earlier MOV. Extra logical uses at
    # the end do not change the positional references in the template.
    uses.extend(v for v in protected if v not in uses)
    selected = replace(inst, defs=tuple(defs), uses=tuple(uses), early=early,
                       copy=False, remat=False, word_copies=())
    return [*inputs, selected, *outputs]


def _fixed(kernel, pins):
    roots = tie_roots(kernel)
    fixed = {roots[v]: n for v, n in pins.items()}
    return {v: fixed[r] for v, r in roots.items() if r in fixed}


def local_writes(kernel: Kernel, pins, bindings: Bindings, copy_pinned=frozenset()):
    """Instantaneous clobbers that could cross another pinned live range.

    A constrained input is written just before its use. A constrained
    output is written at the instruction and copied out just afterwards.
    Other local copies have no lifetime beyond their parent issue site.
    """
    if not bindings or not pins:
        return {}
    pinned = _fixed(kernel, pins)
    covered = {(kernel.regs[v].file, n + lane)
               for v, n in pins.items() for lane in range(kernel.regs[v].width)}
    sites = {i.id: i for i in kernel.instructions}
    result = defaultdict(set)
    for key, base in bindings.items():
        site = key[0]
        if site not in sites:
            raise OperandError(key, "missing", "unknown instruction")
        v = _target(sites[site], key, pinned)
        if v in pinned and key not in copy_pinned:
            continue
        reg = kernel.regs[v]
        for n in range(base, base + reg.width):
            if (reg.file, n) in covered:
                result[site].add(f"{reg.file}{n}")
    return {site: tuple(sorted(words)) for site, words in result.items()}


def materialize(kernel: Kernel, pins, bindings: Bindings, proofs, copy_pinned=frozenset()):
    """Introduce typed copies without changing the editor's semantic graph."""
    if not bindings:
        return kernel, []
    pinned = _fixed(kernel, pins)
    regs = kernel.regs.copy()
    occupied = {i.id for i in kernel.instructions} | regs.keys()
    sites = defaultdict(list)
    for key, base in sorted(bindings.items()):
        if key[0] in proofs:
            raise OperandError(key, "sequence", "restore this sequence before binding an operand")
        sites[key[0]].append((key, base))
    blocks, added, records = [], [], []
    for block in kernel.blocks:
        insts = []
        for inst in block.instructions:
            if inst.id in sites:
                insts.extend(_lower_site(inst, sites.pop(inst.id), regs, pinned, occupied, records, added,
                                         copy_pinned))
            else:
                insts.append(inst)
        blocks.append(replace(block, instructions=tuple(insts)))
    if sites:
        key, _ = next(iter(sites.values()))[0]
        raise OperandError(key, "missing", "unknown instruction")
    return replace(kernel, regs=regs, blocks=tuple(blocks), pins=kernel.pins + tuple(added)), records


def _verify_copy(compiled, key, record, inst, file, first_pc):
    source, base = record["reg"], record["pinned_base"]
    if source not in inst.uses or compiled.allocation.bindings.get(source) != base:
        raise OperandError(key, "lost-pin", f"source {source} did not retain its original group")
    pcs = record["copy_pcs"]
    if not pcs or pcs[-1] >= first_pc:
        raise OperandError(key, "lost-copy", "expected a copy before the constrained use")
    reads, writes = set(), set()
    for pc in pcs:
        op = compiled.machine.instructions[pc]
        reads.update(op.reads)
        writes.update(op.writes.keys() - op.partial)
    required = {(file, base + lane) for lane in range(record["width"])}
    produced = {(file, record["base"] + lane) for lane in range(record["width"])}
    if not required <= reads or not produced <= writes:
        raise OperandError(key, "access", "the copy must read and write both complete groups")
    record["pinned_words"] = [n for _, n in sorted(required)]


def verify_operands(compiled, records):
    if not records:
        return
    pcs = defaultdict(list)
    for pc, site in enumerate(compiled.ids):
        pcs[site].append(pc)
    assigned = compiled.allocation.bindings
    emitted = {i.id: i for i in compiled.allocation.kernel.instructions}
    classes = {"R": "GPR", "UR": "UGPR", "P": "PRED"}
    for record in records:
        key = record["id"], record["role"], record["index"]
        site, role, index = key
        if site not in pcs or site not in emitted or assigned.get(record["value"]) != record["base"]:
            raise OperandError(key, "lost-binding", "assigned code lost the constrained operand")
        inst = emitted[site]
        names = inst.uses if role == "use" else inst.defs
        if index >= len(names) or names[index] != record["value"]:
            raise OperandError(key, "lost-binding", "assignment replaced the constrained value")
        # A component access such as ${1:1} binds the whole group but only
        # the referenced lane needs to appear in the physical read set.
        ordinal = index + (len(inst.defs) if role == "use" else 0)
        lanes = set()
        for m in OPERAND.finditer(inst.text):
            if int(m[1] or m[2]) == ordinal:
                lanes.update(range(record["width"]) if m[3] is None else (int(m[3]),))
        if role == "def" and lanes != set(range(record["width"])):
            raise OperandError(key, "partial", "the template does not define a complete register group")
        expected = {(classes[record["file"]], record["base"] + lane) for lane in lanes}
        actual = set()
        for pc in pcs[site]:
            physical = compiled.machine.instructions[pc]
            if role == "use":
                actual.update(physical.reads)
            else:
                actual.update(physical.writes.keys() - physical.partial)
        if not expected or expected - actual:
            raise OperandError(key, "access", "physical operand access does not match the binding")
        record["words"] = [n for _, n in sorted(expected)]
        record["copy_pcs"] = pcs.get(record["copy"], [])
        if record.get("copy_pinned"):
            _verify_copy(compiled, key, record, inst, classes[record["file"]], pcs[site][0])
