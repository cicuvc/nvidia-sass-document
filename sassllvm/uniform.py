"""Select immutable kernel arguments into the sm_120 uniform register file."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
from functools import lru_cache
import re

import assembler
from assembler.sass_encoder import EncodeError

from .allocation_analysis import AllocationError, LIMITS
from .constraints import merge_constraints
from .model import Inst, Kernel, Reg
from .render import substitute
from .reuse import normalize


_PARAM = re.compile(r"LDC(\.64)? \$0, #param\(([A-Za-z_]\w*)\)")
_WIDE = re.compile(r"IMAD\.WIDE(?:\.U32)? \$0, \$1, (0x[0-9a-f]+), \$2")
_ARITHMETIC = {
    "IADD", "ISUB", "IMUL", "IMAD", "IMAD_WIDE", "ISETP", "ISETP64",
    "IADD64", "ISUB64", "LOP3", "LOP64", "SHL", "SHR", "ASR", "SEL", "SEL64",
    "FADD", "FSUB", "FMUL", "FFMA", "FSETP", "DADD", "DSUB", "DMUL", "DFMA", "DSETP",
}


def _claim(free: set[int], width: int) -> bool:
    if width == 1:
        # Use holes first. Taking half a free pair could needlessly block
        # a later 64-bit argument when some URs are fixed or reserved.
        for base in sorted(free):
            if (base ^ 1) not in free:
                free.remove(base)
                return True
    for base in range(0, LIMITS["UR"], width):
        words = range(base, base + width)
        if all(w in free for w in words):
            free.difference_update(words)
            return True
    return False


def _capacity(kernel, pins, reserved):
    # Reserve disjoint aligned space for every existing UR, even when
    # their live ranges might allow more aggressive sharing.
    free = set(range(LIMITS["UR"])).difference(reserved.get("UR", ()))
    pending = []
    for name, reg in kernel.regs.items():
        if reg.file == "UR":
            if name in pins:
                base = pins[name]
                if type(base) is not int or base < 0:
                    raise AllocationError(f"{name}: invalid pin {base!r}")
                free.difference_update(range(base, base + reg.width))
            else:
                pending.append(reg.width)
    for width in sorted(pending, reverse=True):
        if not _claim(free, width):
            return set()
    return free


@lru_cache(maxsize=512)
def _encodable(text: str, defs: tuple[Reg, ...], uses: tuple[Reg, ...]) -> bool:
    """Check both encoding and the complete input/output sets of this form.

    Distinct words prevent an alias hiding a dropped operand. Test each
    template shape once, independently of virtual names or final allocation.
    """
    kinds = {"R": "GPR", "P": "PRED", "UR": "UGPR"}
    regs, bindings = {}, {}
    outputs, inputs = set(), set()
    for n, reg in enumerate(defs + uses):
        name = str(n)
        regs[name] = reg
        base = n if reg.file == "P" else 4 * n
        bindings[name] = base
        words = outputs if n < len(defs) else inputs
        words.update((kinds[reg.file], base + w) for w in range(reg.width))
    operands = tuple(regs)
    probe = Inst("", text, operands[:len(defs)], operands[len(defs):])
    try:
        body = substitute(probe, regs, bindings)
        lines = [part.strip() + ";[7:7:{}:5:1:0]" for part in body.split(";")]
        machine = assembler.import_sass("\n".join(lines))
        if len(machine.encode()) != len(lines):
            return False
    except (SyntaxError, ValueError, assembler.MatchError, EncodeError):
        return False
    reads, writes = set(), set()
    for op in machine.instructions:
        if (op.missing or op.partial or op.exec.literal is not True
                or any(edge["kind"] != "next" for edge in op.description["flow"])):
            return False
        reads.update(op.reads.keys() - writes)
        writes.update(op.writes)
    return reads == inputs and writes == outputs


def _consumer(inst, regs, stride):
    op = inst.origin.partition(" ")[0]
    if (op not in _ARITHMETIC or inst.effect != "pure" or inst.copy
            or inst.word_copies or inst.ties):
        return None
    # IMAD.WIDE has only one field for either an immediate multiplier
    # or a UR base. Share one MOV32I per scale across address calculations.
    if op == "IMAD_WIDE" and len(inst.uses) == 2 and (match := _WIDE.fullmatch(inst.text)):
        if regs[inst.uses[1]] != Reg("UR", 2) or regs[inst.uses[0]] != Reg():
            return None
        scale = stride(int(match[1], 16))
        inst = replace(inst, text=inst.text.replace(match[1], "$3"),
                       uses=inst.uses + (scale,), alternatives=())

    defs = tuple(regs[v] for v in inst.defs)
    orders = [inst.uses]
    if op == "IADD" and inst.text == "IADD $0, PT, $1, $2" and len(inst.uses) == 2:
        orders.append(inst.uses[::-1])
    for order in orders:
        uses = tuple(regs[v] for v in order)
        variants = [text for text in (inst.text,) + inst.alternatives if _encodable(text, defs, uses)]
        if variants:
            return replace(inst, text=variants[0], alternatives=tuple(variants[1:]), uses=order)
    return None


def _candidates(kernel, sites, pins, fixed):
    """Find whole live ranges contained in the straight-line entry prefix."""
    entry = {}
    for i in kernel.blocks[0].instructions:
        if i.effect == "branch":
            break
        entry[i.id] = len(entry)
    params = dict(kernel.params)
    users, counts = defaultdict(list), Counter()
    for i in sites.values():
        counts.update(i.defs)
        for v in dict.fromkeys(i.uses):
            users[v].append(i.id)

    candidates = []
    for site, position in entry.items():
        inst = sites[site]
        if (site in fixed or inst.effect != "pure" or not inst.remat or inst.uses
                or len(inst.defs) != 1 or inst.alternatives or inst.ties or inst.copy
                or inst.word_copies or not (match := _PARAM.fullmatch(inst.text))):
            continue
        width = 2 if match[1] else 1
        name, = inst.defs
        if (inst.origin.partition(" ")[0] != ("LDC64" if width == 2 else "LDC")
                or params.get(match[2]) != 4 * width or kernel.regs[name] != Reg("R", width)
                or name in pins or counts[name] != 1 or not users[name]
                or any(u in fixed or entry.get(u, -1) <= position for u in users[name])):
            continue
        candidates.append((-width, -len(users[name]), position, inst, users[name]))
    # Test wide arguments first, then prefer those with more consumers.
    return sorted(candidates)


def select_uniforms(kernel: Kernel, *, pins=None, reserved=None, locked=frozenset(),
                    required_reuse=None) -> Kernel:
    """Promote a parameter only if its definition and every use can change.

    Run once after immediate folding and before ordering or editing. Only
    the straight-line entry prefix is considered, with no incoming edges.
    Scalars and pairs keep their original virtual names and source sites.
    """
    pins, reserved = merge_constraints(kernel, pins, reserved)
    fixed = set(locked) | {site for site, _ in normalize(required_reuse)}
    if not kernel.blocks or any(kernel.blocks[0].id in b.successors for b in kernel.blocks):
        return kernel
    free = _capacity(kernel, pins, reserved)
    regs = kernel.regs.copy()
    sites = {i.id: i for i in kernel.instructions}

    strides = {}

    def stride(value):
        if value not in strides:
            name = f"uniform.stride.{value}"
            while name in regs or name in sites:
                name += ".new"
            regs[name] = Reg()
            strides[value] = name
        return strides[value]

    changed = False
    for _, _, _, inst, users in _candidates(kernel, sites, pins, fixed):
        if not free:
            break
        name, = inst.defs
        original = regs[name]
        regs[name] = Reg("UR", original.width)
        replacements = {}
        for use in users:
            replacement = _consumer(sites[use], regs, stride)
            if replacement is None:
                break
            replacements[use] = replacement
        else:
            if _claim(free, original.width):
                sites.update(replacements)
                sites[inst.id] = replace(inst, text=inst.text.replace("LDC", "LDCU", 1))
                changed = True
                continue
        regs[name] = original
    if not changed:
        return kernel

    # Emit only strides that survived the all-uses legality check.
    pending = {v: n for n, v in strides.items()}
    result = []
    for original in kernel.blocks[0].instructions:
        inst = sites[original.id]
        for name in inst.uses:
            if name in pending:
                scale = pending.pop(name)
                result.append(Inst(name, f"MOV32I $0, {scale:#x}", (name,), remat=True,
                                   literal=scale, origin="uniform address stride"))
        result.append(inst)
    for name in pending:
        del regs[name]
    block = replace(kernel.blocks[0], instructions=tuple(result))
    return replace(kernel, regs=regs, blocks=(block,) + kernel.blocks[1:])
