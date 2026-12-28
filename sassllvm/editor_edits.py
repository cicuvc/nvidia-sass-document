"""Transactional changes to selected instructions and allocator inputs."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .editor_bindings import Bindings, local_writes
from .editor_controls import CONTROL_EDITS, ControlPlan
from .editor_regions import region
from .editor_sequences import sequence
from .model import Block, Kernel, Reg
from .ordering import STRATEGIES, order, validate_order, validate_staging_move
from .ordering_staging import INTERLEAVE
from .pipeline import SCOREBOARD_POLICIES
from .reuse import Requirements, normalize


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


def interleave_option(request):
    value = request.get("interleave", "none")
    if value not in INTERLEAVE:
        raise EditError(f"interleave must be one of {', '.join(INTERLEAVE)}")
    return value


@dataclass
class Plan:
    kernel: Kernel
    pins: dict[str, int]
    reserved: dict[str, tuple[int, ...]]
    options: dict[str, bool]
    choices: dict[str, int]
    locked: set[str]
    proofs: dict[str, dict] = field(default_factory=dict)
    required_reuse: Requirements = field(default_factory=dict)
    operand_bindings: Bindings = field(default_factory=dict)
    copy_pinned: set[tuple[str, str, int]] = field(default_factory=set)
    controls: ControlPlan = ControlPlan()
    scoreboards: str = "conservative"
    phi_saves: dict[str, str] = field(default_factory=dict)

    @property
    def region_members(self):
        return {site: anchor for anchor, proof in self.proofs.items() for site in proof.get("sites", ())}

    @property
    def order_locks(self):
        # A private insert reads the anchor's inputs. Pin both positions
        # so the same definitions still reach both sets of uses.
        anchors = {name for site, proof in self.proofs.items() if proof["op"] == "insert"
                   for name in (site, proof["before"])}
        return self.locked | anchors | self.region_members.keys()

    @property
    def clobbers(self):
        return local_writes(self.kernel, self.pins, self.operand_bindings, self.copy_pinned)

    @property
    def timed_phis(self):
        if not self.controls:
            return set()
        required = {s.id for s, _ in self.controls.floors}
        required.update(s.id for w in self.controls.waits for s in (w.target, w.producer))
        # An explicitly timed PHI transfer needs a physical issue slot.
        return {i.id for i in self.kernel.instructions if i.origin == "PHI" and i.id in required}

    @property
    def phi_protected(self):
        return (self.order_locks | self.proofs.keys() | {s for s, _, _ in self.operand_bindings}
                | {s for s, _ in self.required_reuse} | self.timed_phis)


def _replace_block(plan, block, insts):
    plan.kernel = replace(plan.kernel, blocks=tuple(
        replace(b, instructions=tuple(insts)) if b.id == block.id else b
        for b in plan.kernel.blocks))


def _select(inst, choices, n):
    if type(n) is not int or not 0 <= n < len(choices):
        raise EditError(f"{inst.id}: choice must be in [0, {len(choices) - 1}]")
    return replace(inst, text=choices[n], alternatives=choices[:n] + choices[n + 1:])


def _instruction(plan, catalog, edit):
    op = edit["op"]
    needs = ["choice"] if op == "select" else []
    fields(edit, ["id", *needs], ["before", "after", "interleave"] if op == "move" else [])
    site = edit["id"]
    block, i = locate(plan.kernel, site)
    insts = list(block.instructions)
    if site in plan.region_members:
        raise EditError(f"restore region {plan.region_members[site]} before changing {site}")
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
        if site in plan.proofs:
            raise EditError(f"{site}: restore the original template before selecting a variant")
        choices = catalog[site]
        n = edit["choice"]
        insts[i] = _select(insts[i], choices, n)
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
        locks = plan.order_locks
        for other in insts[min(i, j):max(i, j) + 1]:
            if other.id in locks:
                raise EditError(f"{site} cannot cross locked {other.id}")
        validate_staging_move(insts, i, j, interleave_option(edit))
        insts.insert(j, insts.pop(i))
    _replace_block(plan, block, insts)


def _sequence(plan, initial, catalog, edit):
    op = edit["op"]
    if op == "insert":
        fields(edit, ["id", "before", "sass"], ["temps", "uses"])
    elif op == "rewrite":
        fields(edit, ["id", "sass"], ["temps"])
    else:
        fields(edit, ["id"])
    site = edit["id"]
    if not isinstance(site, str) or site in plan.locked:
        raise EditError(f"invalid or locked sequence ID {site!r}")
    block, i = locate(plan.kernel, edit.get("before", site))
    insts, regs = list(block.instructions), plan.kernel.regs.copy()
    anchor = plan.region_members.get(insts[i].id)
    if anchor is not None and not (op == "restore" and anchor == site):
        raise EditError(f"restore region {anchor} before changing {insts[i].id}")
    if op == "restore":
        proof = plan.proofs.pop(site, None)
        if proof is None:
            raise EditError(f"no active sequence at {site}")
        for v in proof["scratch"]:
            if v in plan.pins:
                raise EditError(f"unpin {v} before restoring {site}")
            del regs[v]
        if proof["op"] == "insert":
            insts.pop(i)
        else:
            sites = proof.get("sites", [site])
            start = i - len(sites) + 1
            if [inst.id for inst in insts[start:i + 1]] != sites:
                raise EditError(f"{site}: original region order was lost")
            if "internal" in proof:
                # Restore the original iteration order as well. Allocator
                # tie breaks should see the same input after a round trip.
                internal = set(proof["internal"])
                regs = {v: reg for v, reg in initial.kernel.regs.items() if v in regs or v in internal} | regs
            for n, member in enumerate(sites, start):
                old, j = locate(initial.kernel, member)
                insts[n] = _select(old.instructions[j], catalog[member], plan.choices.get(member, 0))
    else:
        if site in plan.proofs or (op == "insert" and site in catalog):
            raise EditError(f"duplicate sequence ID {site!r}")
        if insts[i].id not in catalog:
            raise EditError("an insert cannot be an anchor or rewrite target")
        # Names elided by active regions are reserved for restoration.
        inst, proof = sequence(insts[i], initial.kernel.regs | regs, edit)
        plan.proofs[site] = proof
        regs.update(dict.fromkeys(proof["scratch"], Reg()))
        insts[i:i + int(op == "rewrite")] = [inst]
    plan.kernel = replace(plan.kernel, regs=regs)
    _replace_block(plan, block, insts)


def _rewrite_region(plan, initial, edit):
    fields(edit, ["ids", "uses", "sass"], ["temps"])
    span = region(plan, edit["ids"])
    regs = plan.kernel.regs.copy()
    insts, proof = span.rewrite(initial.kernel.regs | regs, edit)
    for v in span.internal:
        del regs[v]
    regs.update(dict.fromkeys(proof["scratch"], Reg()))
    plan.proofs[insts[-1].id] = proof
    plan.kernel = replace(plan.kernel, regs=regs)
    members = list(span.block.instructions)
    members[span.start:span.start + len(span.members)] = insts
    _replace_block(plan, span.block, members)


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


def _reuse(plan, initial, edit):
    fields(edit, ["id", "slots"], ["part"])
    site, part = edit["id"], edit.get("part", 0)
    if (not isinstance(site, str) or type(part) is not int
            or not isinstance(edit["slots"], list)):
        raise EditError("reuse needs a string ID, integer part and list of slots")
    key = site, part
    try:
        slots = set(normalize({key: edit["slots"]})[key])
    except ValueError as exc:
        raise EditError(str(exc)) from exc
    active = set(plan.required_reuse.get(key, ()))
    if edit["op"] == "require_reuse":
        locate(plan.kernel, site)
        active.update(slots)
    else:
        if slots.intersection(initial.required_reuse.get(key, ())):
            raise EditError(f"cannot release a kernel reuse requirement at {site}[{part}]")
        if slots - active:
            raise EditError(f"no such active reuse requirement at {site}[{part}]")
        active.difference_update(slots)
    if active:
        plan.required_reuse[key] = tuple(sorted(active))
    else:
        del plan.required_reuse[key]


def _control(plan, edit):
    op = edit["op"]
    if op in ("min_stall", "release_stall"):
        fields(edit, ["id", "cycles"] if op == "min_stall" else ["id"], ["part"])
    else:
        fields(edit, ["id", "producer"], ["part", "producer_part", "field"])
    controls = plan.controls.edit(edit)
    if op in ("min_stall", "wait_for"):
        locate(plan.kernel, edit["id"])
        if op == "wait_for":
            locate(plan.kernel, edit["producer"])
    plan.controls = controls


def _phi_save(plan, edit):
    place = edit["op"] == "place_phi_save"
    fields(edit, ["id", "before"] if place else ["id"])
    if any(not isinstance(value, str) for value in edit.values()):
        raise EditError("PHI save needs string instruction IDs")
    site = edit["id"]
    if place:
        locate(plan.kernel, site)
        locate(plan.kernel, edit["before"])
        # The final order and all hard operand constraints determine
        # whether the position is available, even in a multi-edit batch.
        plan.phi_saves[site] = edit["before"]
    elif plan.phi_saves.pop(site, None) is None:
        raise EditError(f"no fixed PHI save at {site}")


def _bind_operand(plan, edit):
    bind = edit["op"] == "bind_operand"
    fields(edit, ["id", "role", "index"] + (["base"] if bind else []),
           ["copy_pinned"] if bind else [])
    site, role, index = edit["id"], edit["role"], edit["index"]
    if (not isinstance(site, str) or role not in ("def", "use")
            or type(index) is not int or index < 0):
        raise EditError("operand needs a string ID, role def or use, and nonnegative integer index")
    if site in plan.locked:
        raise EditError(f"{site} is locked")
    if site in plan.region_members:
        raise EditError(f"restore region {plan.region_members[site]} before binding {site}")
    key = site, role, index
    if bind:
        locate(plan.kernel, site)
        base = edit["base"]
        if type(base) is not int or base < 0:
            raise EditError("bind_operand needs a nonnegative integer base")
        copy_pinned = edit.get("copy_pinned", False)
        if type(copy_pinned) is not bool or ("copy_pinned" in edit and role != "use"):
            raise EditError("copy_pinned needs a boolean and role use")
        if key in plan.operand_bindings and (plan.operand_bindings[key] != base or
                                              (key in plan.copy_pinned) != copy_pinned):
            raise EditError(f"unbind {site} {role}[{index}] before changing this binding")
        plan.operand_bindings[key] = base
        if copy_pinned:
            plan.copy_pinned.add(key)
    elif plan.operand_bindings.pop(key, None) is None:
        raise EditError(f"no active operand binding at {site} {role}[{index}]")
    else:
        plan.copy_pinned.discard(key)


def order_options(kernel, edit):
    strategy = edit.get("strategy", "default")
    if strategy not in STRATEGIES:
        raise EditError(f"unknown ordering strategy {strategy!r}")
    options = {"strategy": strategy}
    if "interleave" in edit:
        options["interleave"] = interleave_option(edit)
    if "block" in edit:
        block = edit["block"]
        if not isinstance(block, str) or all(b.id != block for b in kernel.blocks):
            raise EditError(f"unknown basic block {block!r}")
        options["block"] = block
    if "pressure_file" in edit:
        if strategy != "pressure" or edit["pressure_file"] not in ("R", "P", "UR"):
            raise EditError("pressure_file needs a pressure order and one of R, P or UR")
        options["pressure_file"] = edit["pressure_file"]
    return options


def change(current: Plan, initial: Plan, catalog, edits) -> Plan:
    if not isinstance(edits, list):
        raise EditError("edits must be a list")
    plan = Plan(current.kernel, current.pins.copy(), current.reserved.copy(),
                current.options.copy(), current.choices.copy(), current.locked.copy(),
                current.proofs.copy(), current.required_reuse.copy(), current.operand_bindings.copy(),
                current.copy_pinned.copy(), current.controls, current.scoreboards, current.phi_saves.copy())
    for edit in edits:
        op = operation(edit)
        if op in ("select", "move", "lock", "unlock"):
            _instruction(plan, catalog, edit)
        elif op in ("insert", "rewrite", "restore"):
            _sequence(plan, initial, catalog, edit)
        elif op == "rewrite_region":
            _rewrite_region(plan, initial, edit)
        elif op in ("pin", "unpin"):
            _pin(plan, initial, edit)
        elif op in ("reserve", "release"):
            _reserve(plan, initial, edit)
        elif op in ("require_reuse", "release_reuse"):
            _reuse(plan, initial, edit)
        elif op in CONTROL_EDITS:
            _control(plan, edit)
        elif op in ("place_phi_save", "release_phi_save"):
            _phi_save(plan, edit)
        elif op in ("bind_operand", "unbind_operand"):
            _bind_operand(plan, edit)
        elif op == "order":
            fields(edit, optional=["strategy", "block", "pressure_file", "interleave"])
            plan.kernel = order(plan.kernel, locked=plan.order_locks, pins=plan.pins, clobbers=plan.clobbers,
                                **order_options(plan.kernel, edit))
        elif op == "scoreboards":
            fields(edit, ["policy"])
            if edit["policy"] not in SCOREBOARD_POLICIES:
                raise EditError(f"scoreboard policy must be one of {', '.join(SCOREBOARD_POLICIES)}")
            plan.scoreboards = edit["policy"]
        elif op == "options":
            fields(edit, optional=plan.options)
            if len(edit) == 1 or any(type(v) is not bool for k, v in edit.items() if k != "op"):
                raise EditError("options needs one or more boolean switches")
            plan.options.update({k: v for k, v in edit.items() if k != "op"})
        else:
            raise EditError(f"unknown edit operation {op!r}")
    # Validate only the final permutation so an entire chain can move in one edit.
    original_sites = tuple(replace(b, instructions=tuple(i for i in b.instructions if i.id in catalog))
                           for b in plan.kernel.blocks)
    # Every move checks its own staging policy and each order pass uses its
    # requested edges. Validate the immutable data, memory and collective
    # precedences even after earlier, explicitly interleaved transactions.
    validate_order(initial.kernel, replace(plan.kernel, blocks=original_sites), interleave="all")
    return plan
