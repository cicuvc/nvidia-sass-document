"""Physical instruction indices and possible sm_120 in-kernel issue paths."""
from dataclasses import dataclass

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


def conditional_transfer(inst):
    if inst.pred not in (None, 7) or getattr(inst, 'pred_not', False):
        return True
    if any(o.kind in (K.PRED, K.UPRED) and (o.value != 7 or o.lnot) for o in inst.operands):
        return True
    # URb on BRA/JMP is a lane selector. URa on BRXU/JMXU is the
    # destination itself and does not imply fall-through.
    return inst.mnemonic.upper() in ('BRA', 'JMP', 'EXIT') and (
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
    successors, drains, leaders = [], set(), {0}
    linear = True
    for pc, inst in enumerate(function.instructions):
        if pc != inst.id:
            raise ValueError("scheduling requires a Machine IR snapshot with current layout and CFG")
        inst.check_scheduling_binding()
        targets = [edge.target for edge in inst.edges if edge.target is not None]
        # As in the text scheduler, a call's local issue path resumes at
        # its continuation. Callee clobbers and return timing are external.
        if any(edge.kind == "call" for edge in inst.edges):
            successors.append(tuple(edge.target for edge in inst.edges if edge.kind == "continuation"))
            continue
        if "external target" in inst.missing:
            raise ValueError(f'invalid in-kernel {inst.mnemonic} target at instruction {pc}')
        if "indirect_targets" in inst.missing:
            if indirect_policy == "require":
                raise ValueError(f'{inst.mnemonic} at instruction {pc} requires in-kernel indirect_targets')
            drains.add(pc)
            targets.extend(sorted({i for i in function.labels.values() if i < size}))
        successors.append(tuple(dict.fromkeys(targets)))
        if any(edge.kind != "next" for edge in inst.edges):
            leaders.update(targets)
            leaders.add(pc + 1)
            if inst.mnemonic != "EXIT" or pc != size - 1 or inst.guard is not None:
                linear = False
        elif inst.mnemonic in CONTROL_FLOW:
            linear = False
    reached, blocks = partition(successors, leaders)
    return ControlFlow(successors, reached, blocks, linear, frozenset(drains))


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
        conditional = conditional_transfer(inst)
        record = match.variant.get('record')
        if record:
            transfer = next((edge for edge in record['flow'] if edge['kind'] != 'next'), {})
            destination = transfer.get('target', {})
            relative = transfer.get('kind') == 'branch' and destination['kind'] == 'relative'
            indirect = transfer.get('kind') == 'indirect' or destination.get('kind') == 'absolute'
            terminal = transfer.get('kind') in ('exit', 'return', 'trap')
        else:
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
