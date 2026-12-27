"""Transactional changes to selected instructions and allocator inputs."""
from __future__ import annotations

from dataclasses import dataclass, replace

from .model import Block, Kernel
from .ordering import order, validate_order


class EditError(ValueError):
    """Invalid agent command or edit."""


def operation(record):
    if not isinstance(record, dict) or not isinstance(record.get("op"), str):
        raise EditError("expected an object with a string 'op'")
    return record["op"]


def fields(record, required=(), optional=()):
    missing = set(required) - record.keys()
    unknown = record.keys() - {"op", *required, *optional}
    if missing:
        raise EditError(f"{record['op']} needs {sorted(missing)}")
    if unknown:
        raise EditError(f"{record['op']} has unknown fields {sorted(map(str, unknown))}")


def locate(kernel: Kernel, site: str) -> tuple[Block, int]:
    for block in kernel.blocks:
        for i, inst in enumerate(block.instructions):
            if inst.id == site:
                return block, i
    raise EditError(f"unknown instruction {site!r}")


@dataclass
class Plan:
    kernel: Kernel
    pins: dict[str, int]
    reserved: dict[str, tuple[int, ...]]
    options: dict[str, bool]
    choices: dict[str, int]
    locked: set[str]


def _instruction(plan, catalog, edit):
    op = edit["op"]
    needs = {"select": ["choice"]}.get(op, [])
    fields(edit, ["id", *needs], ["before", "after"] if op == "move" else [])
    site = edit["id"]
    block, i = locate(plan.kernel, site)
    insts = list(block.instructions)
    if op == "lock":
        plan.locked.add(site)
        return
    if op == "unlock":
        if site not in plan.locked:
            raise EditError(f"{site} is not locked")
        plan.locked.remove(site)
        return
    if site in plan.locked:
        raise EditError(f"{site} is locked")
    if op == "select":
        choices = catalog[site]
        n = edit["choice"]
        if type(n) is not int or not 0 <= n < len(choices):
            raise EditError(f"{site}: choice must be in [0, {len(choices) - 1}]")
        insts[i] = replace(insts[i], text=choices[n], alternatives=choices[:n] + choices[n+1:])
        if n:
            plan.choices[site] = n
        else:
            plan.choices.pop(site, None)
    else:
        if ("before" in edit) == ("after" in edit):
            raise EditError("move needs exactly one of 'before' and 'after'")
        dest = edit.get("before", edit.get("after"))
        if dest == site:
            raise EditError(f"{site} cannot move relative to itself")
        target, j = locate(plan.kernel, dest)
        if target.id != block.id:
            raise EditError("move cannot change basic blocks")
        j += int("after" in edit) - int(i < j)
        for other in insts[min(i, j):max(i, j) + 1]:
            if other.id in plan.locked:
                raise EditError(f"{site} cannot cross locked {other.id}")
        insts.insert(j, insts.pop(i))
    plan.kernel = replace(plan.kernel, blocks=tuple(
        replace(b, instructions=tuple(insts)) if b.id == block.id else b
        for b in plan.kernel.blocks))


def _pin(plan, initial, edit):
    op = edit["op"]
    fields(edit, ["reg", "base"] if op == "pin" else ["reg"])
    reg = edit["reg"]
    if not isinstance(reg, str) or reg not in plan.kernel.regs:
        raise EditError(f"unknown register {reg!r}")
    if op == "pin":
        base = edit["base"]
        if type(base) is not int or base < 0:
            raise EditError("pin needs a nonnegative integer base")
        if reg in plan.pins and plan.pins[reg] != base:
            raise EditError(f"{reg} is already pinned at {plan.pins[reg]}")
        plan.pins[reg] = base
    else:
        if reg in initial.pins:
            raise EditError(f"cannot remove the kernel pin on {reg}")
        if plan.pins.pop(reg, None) is None:
            raise EditError(f"{reg} is not pinned")


def _reserve(plan, initial, edit):
    fields(edit, ["file", "words"])
    file, words = edit["file"], edit["words"]
    if file not in ("R", "UR", "P"):
        raise EditError(f"unknown register file {file!r}")
    if not isinstance(words, list) or not words or any(type(w) is not int for w in words):
        raise EditError("words must be a nonempty list of physical register numbers")
    reserved = set(plan.reserved.get(file, ()))
    if edit["op"] == "reserve":
        reserved.update(words)
    else:
        if set(words).intersection(initial.reserved.get(file, ())):
            raise EditError("cannot release a kernel reservation")
        if set(words) - reserved:
            raise EditError("cannot release unreserved words")
        reserved.difference_update(words)
    if reserved:
        plan.reserved[file] = tuple(sorted(reserved))
    else:
        plan.reserved.pop(file, None)


def change(current: Plan, initial: Plan, catalog, edits) -> Plan:
    if not isinstance(edits, list):
        raise EditError("edits must be a list")
    plan = Plan(current.kernel, current.pins.copy(), current.reserved.copy(),
                current.options.copy(), current.choices.copy(), current.locked.copy())
    for edit in edits:
        op = operation(edit)
        if op in ("select", "move", "lock", "unlock"):
            _instruction(plan, catalog, edit)
        elif op in ("pin", "unpin"):
            _pin(plan, initial, edit)
        elif op in ("reserve", "release"):
            _reserve(plan, initial, edit)
        elif op == "order":
            fields(edit)
            plan.kernel = order(plan.kernel, locked=plan.locked)
        elif op == "options":
            fields(edit, optional=plan.options)
            if len(edit) == 1 or any(type(v) is not bool for k, v in edit.items() if k != "op"):
                raise EditError("options needs one or more boolean switches")
            plan.options.update({k: v for k, v in edit.items() if k != "op"})
        else:
            raise EditError(f"unknown edit operation {op!r}")
    # Validate only the final permutation so an entire chain can move in one edit.
    validate_order(initial.kernel, plan.kernel)
    return plan
