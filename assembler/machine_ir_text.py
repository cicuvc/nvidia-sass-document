"""Linear inspection format for physical SASS and its register SSA."""
from collections import defaultdict
from json import dumps

from .machine_ir import RelativeTarget


_FILES = {"GPR": "R", "UGPR": "UR", "PRED": "P", "UPRED": "UP"}
_FIELDS = {"wr_sb": "wr", "rd_sb": "rd", "req_bits": "wait",
           "stall": "stall", "yield_val": "yield", "batch_t": "batch"}


def _physical(word):
    file, index = word
    return _FILES.get(file, file + ".") + str(index)


def _attributes(inst):
    attrs = []
    for key, label in _FIELDS.items():
        if key not in inst.controls:
            continue
        value = inst.controls[key]
        if key == "req_bits":
            value = "[" + ",".join(f"sb{b}" for b in sorted(value)) + "]"
        elif key == "batch_t" and inst.reuse_mask:
            label = "reuse"
            value = "[" + ",".join(inst.reuse_slots) + "]"
        elif key in ("wr_sb", "rd_sb"):
            value = "none" if value == 7 else f"sb{value}"
        attrs.append(f"{label}={value}")
    if inst.required_waits:
        attrs.append("required_waits=[" + ",".join(f"sb{b}" for b in sorted(inst.required_waits)) + "]")
    if inst.pins:
        names = []
        for key, label in _FIELDS.items():
            if key in inst.pins:
                names.append("reuse" if key == "batch_t" and inst.reuse_mask else label)
        attrs.append("pin=[" + ",".join(names) + "]")
    if inst.missing:
        attrs.append("needs=" + dumps(inst.missing))
    return " {" + ", ".join(attrs) + "}" if attrs else ""


def _rhs(inst, reads, exec_name):
    # The bound form supplies slot order and connector names, including implicit
    # reads and multiword operands. Keep literals for dynamically indexed slots.
    by_role = defaultdict(list)
    outputs = {role for roles in inst.writes.values() for role in roles}
    for word, roles in sorted(inst.data_reads.items()):
        for role in sorted(roles) or [word[0].lower()]:
            by_role[role].append(reads[word])
    args = []
    pred = inst.exec
    if pred.literal is not True:
        if exec_name is None:
            prefix = _FILES[pred.file]
            exec_name = prefix + ("T" if pred.index == 7 else str(pred.index))
        args.append("exec=" + ("!" if pred.negated else "") + exec_name)
    syntax = inst.description["syntax"]
    defaults = syntax["binding_defaults"]
    groups = inst.variant["_op_groups"]
    singles = {g[0]["name"] for g in groups if len(g) == 1}
    types = {slot["name"]: slot["type"] for g in groups for slot in g}
    sentinels = {"Register": (255, "RZ"), "UniformRegister": (255, "URZ"),
                 "Predicate": (7, "PT"), "UniformPredicate": (7, "UPT")}
    indexed = {r for e in inst.description["effects"] if e["place"]["kind"] == "indexed"
               for r in e["connectors"]}
    for slot, value in inst.slots.items():
        if slot in by_role and slot not in indexed:
            values = by_role.pop(slot)
            operand = values[0] if len(values) == 1 else "(" + ", ".join(values) + ")"
        elif slot in outputs and slot not in indexed:
            continue
        elif isinstance(value, RelativeTarget):
            operand = f"bb.{value.instruction}"
        elif slot.endswith(("_not", "_negated")) and value == 0:
            continue
        elif slot not in singles and value == defaults.get(slot):
            continue
        elif types.get(slot) in sentinels and value == sentinels[types[slot]][0]:
            operand = sentinels[types[slot]][1]
        elif slot.endswith("_raw32") and value == inst.slots.get(slot[:-6]):
            continue
        else:
            operand = hex(value) if type(value) is int and value >= 256 else str(value)
        args.append(f"{slot}={operand}")
    for role, values in by_role.items():
        args.append(f"{role}=(" + ", ".join(values) + ")")
    return inst.opcode + (" " + ", ".join(args) if args else "")


def format_mir(function, *, ssa=True):
    """Print ordered blocks, register bindings, control attributes and CFG edges."""
    graph = function.register_ssa() if ssa else None
    by_id = {inst.id: inst for inst in function.instructions}
    names = {}

    def name(value):
        if value not in names:
            names[value] = f"%{len(names)}"
        return names[value]

    def binding(value):
        return name(value) + "@" + _physical(value.word)

    params = ", ".join(f"{p.name}<{p.size}>" for p in function.params)
    lines = [f"machine @{function.name or 'anonymous'}({params}) target={function.target} {{"]
    for key, val in function.attributes.items():
        lines.append(f"  attribute {key}={dumps(val)}")
    if function.required_reuse:
        marks = ", ".join(f"i{instruction}:{slot}"
                          for instruction, slot in function.required_reuse)
        lines.append(f"  required_reuse [{marks}]")
    stream_sites = set()
    for stream in function.scoreboard_streams:
        stream_sites.update(i for i, _ in stream.claims)
        stream_sites.update(stream.waits)
        claims = ", ".join(f"i{i}.{field}" for i, field in stream.claims)
        waits = ", ".join(f"i{i}" for i in stream.waits)
        board = "" if stream.fixed_board is None else f" fixed=SB{stream.fixed_board}"
        lines.append(f"  scoreboard_stream {stream.name} claims=[{claims}] threshold_waits=[{waits}]{board}")
    for pc, sources in sorted(function.completion_waits.items()):
        stream_sites.add(pc)
        stream_sites.update(i for i, _ in sources)
        claims = ", ".join(f"i{i}.{field}" for i, field in sources)
        lines.append(f"  completion_wait i{pc} [{claims}]")
    arguments = defaultdict(list)
    merges = defaultdict(list)
    if graph is not None:
        live_ins = set()
        for arg, incoming in graph.incoming.items():
            arguments[arg.site].append(arg)
            if None in incoming:
                live_ins.add(incoming[None])
        if live_ins:
            lines.append("  liveins " + ", ".join(binding(v) for v in sorted(live_ins, key=lambda v: v.word)))
        for value in graph.merges:
            merges[value.site].append(value)

    for block in function.blocks:
        use_ssa = graph is not None and block.id in graph.reachable_blocks
        suffix = " [unreachable]" if graph is not None and not use_ssa else ""
        lines.append(f"bb.{block.id}{suffix}:")
        for arg in sorted(arguments[block.id], key=lambda v: v.word):
            lhs = binding(arg)
            incoming = []
            for pred, value in graph.incoming[arg].items():
                label = "entry" if pred is None else f"bb.{pred}"
                incoming.append(f"[{label}, {name(value)}]")
            lines.append(f"  {lhs} = PHI " + ", ".join(incoming))
        for i in block.instructions:
            inst = by_id[i]
            defs = []
            distinct_roles = {role for roles in inst.writes.values() for role in roles}
            for w, roles in sorted(inst.writes.items()):
                dst = binding(graph.definitions[i, w]) if use_ssa else _physical(w)
                if roles and len(distinct_roles) > 1:
                    dst += "[" + "|".join(sorted(roles)) + "]"
                defs.append(dst)
            reads = {w: name(graph.reads[i, w]) if use_ssa else _physical(w) for w in inst.data_reads}
            exec_value = graph.exec_value(inst) if use_ssa else None
            exec_name = name(exec_value) if exec_value is not None else None
            lhs = ", ".join(defs) + " = " if defs else ""
            site = f"i{i} " if i in stream_sites else ""
            lines.append(f"  {site}{lhs}{_rhs(inst, reads, exec_name)}{_attributes(inst)}")
            for merged in sorted(merges[i], key=lambda v: v.word):
                fresh, old = graph.merges[merged]
                lines.append(f"  {binding(merged)} = MERGE_WRITTEN {name(fresh)}, {name(old)}")
        if block.edges:
            edges = [e.kind if e.target is None else f"{e.kind} bb.{e.target}" for e in block.edges]
            lines.append("  successors " + ", ".join(edges))
    lines.append("}")
    return "\n".join(lines)
