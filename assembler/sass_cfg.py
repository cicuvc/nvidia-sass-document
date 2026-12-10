"""Physical instruction indices and possible sm_120 in-kernel issue paths."""
from collections import defaultdict
from dataclasses import dataclass, field

from .sass_isa import RULES
from .operand import OperandKind as K


INDIRECT = {'BRX', 'BRXU', 'JMX', 'JMXU', 'JMP'}
CONTROL_FLOW = INDIRECT | {'BRA', 'EXIT', 'BSSY', 'BSYNC', 'BREAK', 'YIELD'}


def resolve_labels(inst, address, byte_labels):
    """Replace label operands with byte displacements from the following instruction."""
    for operand in inst.operands:
        if operand.kind == K.LABEL:
            if operand.value not in byte_labels:
                raise ValueError(f'undefined label {operand.value!r}')
            operand.kind = K.IMM_S
            operand.value = byte_labels[operand.value] - address - 16


def instruction_layout(parsed):
    instructions, labels = [], {}
    for inst in parsed:
        if inst.mnemonic == '_label_':
            if inst.label in labels:
                raise ValueError(f'duplicate label {inst.label!r}')
            labels[inst.label] = len(instructions)
        elif inst.mnemonic != '_coop_group_':
            instructions.append(inst)
    byte_labels = {name: pc * 16 for name, pc in labels.items()}
    for pc, inst in enumerate(instructions):
        if inst.mnemonic.upper() in {'JMP', 'JMX', 'JMXU'} and any(
                op.kind == K.LABEL for op in inst.operands):
            raise ValueError(f'absolute jump at instruction {pc} cannot take a relative label')
        resolve_labels(inst, pc * 16, byte_labels)
    return instructions, labels


@dataclass
class ControlFlow:
    successors: list
    reachable: set
    blocks: list
    linear: bool
    drains: frozenset = frozenset()
    exec_users: dict = field(default_factory=dict)
    opaque_calls: frozenset = frozenset()


def conditional_transfer(inst):
    if inst.pred not in (None, 7) or getattr(inst, 'pred_not', False):
        return True
    if any(o.kind in (K.PRED, K.UPRED) and (o.value != 7 or o.lnot) for o in inst.operands):
        return True
    # URb on BRA/JMP is a lane selector. URa on BRXU/JMXU is the
    # destination itself and does not imply fall-through.
    return inst.mnemonic.upper() in RULES['lane_selected_transfers'] and (
        any(o.kind == K.UREG for o in inst.operands) or bool(getattr(inst, 'modifiers', ())))


def partition(successors, leaders):
    reached = set()
    pending = [0] if successors else []
    while pending:
        pc = pending.pop()
        if pc not in reached:
            reached.add(pc)
            pending.extend(successors[pc])
    blocks = []
    for start in sorted(leaders & reached):
        stop = start + 1
        while stop in reached and stop not in leaders:
            stop += 1
        blocks.append(range(start, stop))
    return reached, blocks


def target_indices(labels, size, mapping):
    def index(ref):
        pc = labels.get(ref) if isinstance(ref, str) else ref
        if type(pc) is not int or not 0 <= pc < size:
            raise ValueError(f'invalid in-kernel instruction target {ref!r}')
        return pc

    result = {}
    for site, targets in (mapping or {}).items():
        pc = index(site)
        if pc in result or isinstance(targets, (str, bytes)):
            raise ValueError(f'invalid or duplicate indirect target list at {site!r}')
        result[pc] = tuple(index(target) for target in targets)
    return result


def machine_control_flow(function, indirect_policy):
    """Project Machine IR issue edges into the physical gap solver's CFG."""
    if indirect_policy not in ("require", "drain"):
        raise ValueError(f'unsupported indirect policy {indirect_policy!r}')
    size = len(function.instructions)
    if sum(len(block.instructions) for block in function.blocks) != size:
        raise ValueError("scheduling requires a Machine IR snapshot with current layout and CFG")
    from .scheduling_profile import PROFILE
    from .machine_ssa import execution_wait_users
    successors, drains, leaders = [], set(), {0}
    boundaries = set()
    calls, returns, opaque = {}, set(), set()
    callers_by_entry = defaultdict(set)
    linear = True
    for pc, inst in enumerate(function.instructions):
        if pc != inst.id:
            raise ValueError("scheduling requires a Machine IR snapshot with current layout and CFG")
        inst.check_scheduling_binding()
        targets = [edge.target for edge in inst.edges if edge.target is not None]
        transfer = any(edge.kind != "next" for edge in inst.edges)
        if transfer or inst.mnemonic in PROFILE.execution_boundaries:
            boundaries.add(pc)
        entries = [e.target for e in inst.edges if e.kind == "call"]
        if entries:
            following = tuple(e.target for e in inst.edges if e.kind == "continuation")
            calls[pc] = following
            leaders.update(following)
            if None in entries:
                opaque.add(pc)
                drains.update((pc, *following))
                targets = list(following)
            else:
                for entry in entries:
                    callers_by_entry[entry].add(pc)
                targets = entries + [e.target for e in inst.edges if e.kind == "next"]
        elif any(e.kind == "return" for e in inst.edges):
            returns.add(pc)
        elif "external target" in inst.missing:
            raise ValueError(f'invalid in-kernel {inst.mnemonic} target at instruction {pc}')
        elif "indirect_targets" in inst.missing:
            if indirect_policy == "require":
                raise ValueError(f'{inst.mnemonic} at instruction {pc} requires in-kernel indirect_targets')
            drains.add(pc)
            targets.extend(sorted({i for i in function.labels.values() if i < size}))
        successors.append(tuple(dict.fromkeys(targets)))
        if transfer:
            leaders.update(targets)
            leaders.add(pc + 1)
            if not any(e.kind == "exit" for e in inst.edges) or pc != size - 1 or inst.guard is not None:
                linear = False
        elif pc in boundaries:
            linear = False
    # Find each helper's own exits. A nested call resumes locally at its
    # continuation in this walk; its RET belongs to the nested helper.
    return_targets = defaultdict(set)
    # An unreachable call to a shared helper must not manufacture an
    # inbound return edge to the middle of a separate code island.
    possible = set()
    if callers_by_entry:
        may_resume = [edges + calls.get(pc, ()) for pc, edges in enumerate(successors)]
        possible, _ = partition(may_resume, set())
    for entry, callers in callers_by_entry.items():
        sites = {target for caller in callers & possible for target in calls[caller]}
        if not sites:
            continue
        pending, seen = [entry], set()
        while pending:
            pc = pending.pop()
            if pc in seen:
                continue
            seen.add(pc)
            if pc in returns:
                return_targets[pc].update(sites)
            pending.extend(calls.get(pc, successors[pc]))
    for pc, sites in return_targets.items():
        successors[pc] = tuple(sorted(set(successors[pc]) | sites))
    reached, blocks = partition(successors, leaders)
    # A predicated first instruction can drain only its participating lanes.
    # Carry the external return obligation along every remaining issue path.
    opaque.intersection_update(reached)
    pending = [target for pc in opaque for target in calls[pc]]
    seen = set()
    while pending:
        pc = pending.pop()
        if pc in seen:
            continue
        seen.add(pc)
        drains.add(pc)
        inst = function.instructions[pc]
        if inst.exec.consulted and inst.guard is not None:
            pending.extend(successors[pc])
    return ControlFlow(successors, reached, blocks, linear, frozenset(drains & reached),
                       execution_wait_users(function, blocks, boundaries), frozenset(opaque))


def control_flow(instructions, matches, labels, indirect_targets=None,
                 indirect_policy="require"):
    if indirect_policy not in ("require", "drain"):
        raise ValueError(f'unsupported indirect policy {indirect_policy!r}')
    n = len(instructions)
    supplied = target_indices(labels, n, indirect_targets)
    successors = []
    drains = set()
    leaders = {0}
    linear = True
    for pc, (inst, match) in enumerate(zip(instructions, matches, strict=True)):
        name = inst.mnemonic.upper()
        following = (pc + 1,) if pc + 1 < n else ()
        # Explicit Pp/UPq/UR operands and guard negation can all enable
        # fall-through. For non-default branch modes keep both outcomes.
        record = match.variant.get('record')
        if record:
            from .catalog_v2 import bound_flow, sm120_backend
            db = sm120_backend()[0].db
            flow = bound_flow(record, match.slot_map, inst.modifiers, db['profile'], db)
            conditional = any(e['kind'] == 'next' for e in flow)
            transfer = next((edge for edge in flow if edge['kind'] != 'next'), {})
            destination = transfer.get('target', {})
            relative = transfer.get('kind') == 'branch' and destination['kind'] == 'relative'
            indirect = transfer.get('kind') == 'indirect' or destination.get('kind') == 'absolute'
            terminal = transfer.get('kind') in ('exit', 'return', 'trap')
        else:
            conditional = conditional_transfer(inst)
            relative = name == 'BRA'
            indirect = name in INDIRECT
            terminal = name == 'EXIT'
        if relative:
            off = match.slot_map[destination['bytes']['slot'] if record else 'sImm']
            if off % 16:
                raise ValueError(f'unaligned BRA displacement {off} at instruction {pc}')
            target = pc + 1 + off // 16
            if not 0 <= target < n:
                raise ValueError(f'invalid in-kernel BRA target {target} at instruction {pc}')
            targets = (target,)
        elif indirect:
            targets = supplied.pop(pc, ())
            if not targets:
                if indirect_policy == "drain":
                    drains.add(pc)
                    targets = tuple(sorted(set(labels.values())))
                else:
                    raise ValueError(
                        f'{name} at instruction {pc} requires in-kernel indirect_targets')
        elif terminal:
            targets = ()
        else:
            # BSSY arms a mask. BSYNC resumes at the next PC on sm_120.
            # BREAK removes participants and also falls through.
            successors.append(following)
            if name in CONTROL_FLOW:
                linear = False
            continue
        edges = tuple(dict.fromkeys(targets + (following if conditional else ())))
        successors.append(edges)
        leaders.update(edges)
        leaders.update(following)
        if name != 'EXIT' or pc != n - 1 or conditional:
            linear = False
    if supplied:
        raise ValueError(f'indirect_targets supplied for non-indirect instructions {sorted(supplied)}')
    reached, blocks = partition(successors, leaders)
    return ControlFlow(successors, reached, blocks, linear, frozenset(drains))
