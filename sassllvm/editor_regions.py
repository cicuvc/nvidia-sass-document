"""Prove and replace one contiguous, single-result region of scalar SASS."""
from __future__ import annotations

from dataclasses import dataclass

from .editor_sequences import SequenceError, reference_text, replacement, scratch_names
from .model import Block, Inst, Reg


@dataclass(frozen=True)
class Region:
    block: Block
    start: int
    members: tuple[Inst, ...]
    inputs: tuple[str, ...]
    internal: tuple[str, ...]
    reference: str

    def describe(self):
        ids = [i.id for i in self.members]
        return {"scope": "region", "block": self.block.id, "id": ids[-1],
                "output": self.members[-1].defs[0], "internal": list(self.internal),
                "edit": {"op": "rewrite_region", "ids": ids, "uses": list(self.inputs),
                         "temps": len(self.internal), "sass": self.reference}}

    def rewrite(self, regs, edit):
        last = self.members[-1]
        if edit["uses"] != list(self.inputs):
            raise SequenceError(f"{last.id}: expected region inputs {list(self.inputs)}")
        scratch = scratch_names(last.id, regs, edit)
        inst, proof = replacement(last, self.reference, len(self.internal), self.inputs, scratch, edit)
        proof.update(op="rewrite_region", sites=[i.id for i in self.members], scratch=list(scratch),
                     internal=list(self.internal), inputs=list(self.inputs), output=last.defs[0])
        # Zero-issue placeholders preserve the selected IDs for order checks,
        # inspection, diffs and exact restoration. They have no operands.
        empty = [Inst(i.id, "", origin=i.origin, flags=i.flags) for i in self.members[:-1]]
        return [*empty, inst], proof


def region(plan, ids) -> Region:
    """Compute the same input/output contract for inspection and editing."""
    if (not isinstance(ids, list) or not 2 <= len(ids) <= 8
            or any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids)):
        raise SequenceError("a region needs 2 to 8 distinct instruction IDs")
    sites = set(ids)
    reserved = plan.order_locks | plan.proofs.keys()
    reserved.update(site for site, _ in plan.required_reuse)
    reserved.update(site for site, _, _ in plan.operand_bindings)
    if sites & reserved:
        raise SequenceError(f"region overlaps a binding, lock or sequence at {sorted(sites & reserved)}")

    kernel = plan.kernel
    found = next(((b, n) for b in kernel.blocks for n, i in enumerate(b.instructions) if i.id == ids[0]), None)
    if found is None:
        raise SequenceError(f"unknown region start {ids[0]!r}")
    block, start = found
    members = block.instructions[start:start + len(ids)]
    if [i.id for i in members] != ids:
        raise SequenceError("region IDs must be consecutive in the current order within one block")

    inputs, definitions = [], []
    for inst in members:
        if (inst.effect != "pure" or inst.ties or len(inst.defs) != 1
                or any(kernel.regs[v] != Reg() for v in inst.defs + inst.uses)):
            raise SequenceError(f"{inst.id}: expected a pure, untied scalar i32 instruction")
        for v in inst.uses:
            if v not in definitions and v not in inputs:
                inputs.append(v)
        dst, = inst.defs
        if dst in definitions or dst in inputs:
            raise SequenceError(f"{inst.id}: region redefines {dst}")
        definitions.append(dst)
    if len(inputs) > 4:
        raise SequenceError("a region can have at most four independent scalar inputs")

    internal = definitions[:-1]
    private = set(internal)
    if private & (plan.pins.keys() | dict(kernel.aliases).keys()):
        raise SequenceError("cannot eliminate a pinned or named intermediate")
    # Require wholly private intermediate names. This conservative check
    # covers successor uses, loop-carried values and other definitions.
    for inst in kernel.instructions:
        if inst.id not in sites and (exposed := private.intersection(inst.defs + inst.uses)):
            raise SequenceError(f"region intermediate {sorted(exposed)} also referenced by {inst.id}")

    names = {v: f"${i}" for i, v in enumerate(inputs, 1)}
    names.update({v: f"$t{i}" for i, v in enumerate(internal)})
    names[definitions[-1]] = "$0"
    reference = "; ".join(reference_text(inst, names) for inst in members)
    if reference.count(";") >= 16:
        raise SequenceError("a region can have at most 16 original operations")
    return Region(block, start, members, tuple(inputs), tuple(internal), reference)
