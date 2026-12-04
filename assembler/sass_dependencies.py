"""Bind matched sm_120 instruction operands to physical words and latency connectors."""
from collections import defaultdict
from dataclasses import dataclass

from .operand import OperandKind
from .sass_cfg import CONTROL_FLOW
from .sass_effects import physical_effects
from .sass_depcheck import classify, depbar_targets, RD_WR_SCBD, WR_SCBD
from .stall_solver import Gap


# Instruction forms whose implicit operands and write directions are modeled.
SUPPORTED = frozenset("""
    IADD IADD3 IADD32I IMAD IMAD32I FFMA FFMA32I FMUL FADD FSEL SEL LOP3
    SHF LEA PRMT MOV MOV32I UMOV UIADD3 UIMAD ULOP3 ULEA USHF ISETP UISETP FSETP
    PLOP3 PSETP UPLOP3 P2R R2P UP2UR UR2UP USEL R2UR
    DFMA DADD DMUL DSETP FSET FLO POPC I2F IMNMX S2UR BAR MEMBAR
    HMMA IMMA DMMA HFMA2 HADD2 HMUL2 LDS LDG LDC LDCU S2R MUFU STG STS
    LDGSTS LDGDEPBAR DEPBAR NOP EXIT RPCMOV USETMAXREG UCGABARSET UCGABAR_SET UCGABARARV UCGABAR_ARV
    UCGABARGET UCGABAR_GET UCGABARWAIT UCGABAR_WAIT
""".split()) | CONTROL_FLOW
# For these observed sm_120 forms, the caller supplies the scoreboard protocol.
# The ordinary binder still tracks all explicit register operands and ranges.
MANUAL_PROTOCOL = {
    'FENCE': {('VIEW', 'ASYNC', 'S')},
    'SYNCS': {('EXCH', '64'), ('ARRIVE', 'TRANS64'), ('ARRIVE', 'TRANS64', 'A1T0'),
              ('PHASECHK', 'TRANS64', 'TRYWAIT')},
    'UTMALDG': {('2D',)},
    'ELECT': {()},
}
_TYPES = {'Register': 'GPR', 'NonZeroRegister': 'GPR', 'UniformRegister': 'UGPR',
          'Predicate': 'PRED', 'UniformPredicate': 'UPRED'}


@dataclass
class Operation:
    name: str
    reads: dict
    writes: dict
    partial: set
    guarded: bool
    conditions: frozenset
    cls: int
    minimum: int
    group_wait: int | None = None
    depbar_drains: frozenset = frozenset()

    def depbar_waits_for(self, sb):
        return sb == self.group_wait or sb in self.depbar_drains


def bind_instruction(inst, match, db, model):
    variant, slots = match.variant, match.slot_map
    name = variant['mnemonic']
    props = match.description['properties'] if match.description else variant['properties']
    kind = props['INSTRUCTION_TYPE']
    if name == 'BAR':
        mods = [m.upper() for m in inst.modifiers]
        sync = 'SYNC' in mods and len(inst.operands) == 1
        reduction = (mods == ['RED', 'AND', 'DEFER_BLOCKING'] and len(inst.operands) == 2
                     and inst.operands[1].kind == OperandKind.PRED)
        if not ((sync or reduction) and inst.operands[0].kind == OperandKind.IMM_U):
            raise ValueError('unsupported BAR form for automatic scheduling')
    manual = tuple(m.upper() for m in inst.modifiers) in MANUAL_PROTOCOL.get(name, ())
    if (name not in SUPPORTED and not manual) or kind not in {
        'INST_TYPE_COUPLED_MATH', 'INST_TYPE_DECOUPLED_RD_SCBD', 'INST_TYPE_DECOUPLED_WR_SCBD',
        'INST_TYPE_DECOUPLED_RD_WR_SCBD', 'INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD'
    }:
        raise ValueError(f'unsupported automatic scheduling for {name} ({kind})')
    reads, writes, partial, guarded, conditions = physical_effects(inst, match, db, model)
    group_wait = None
    drains = frozenset()
    if name == 'DEPBAR':
        group_wait = slots.get('sbidx')
        drains = frozenset(sb for sb, threshold in depbar_targets(slots) if threshold == 0)
    return Operation(name, dict(reads), dict(writes), partial, guarded, conditions,
                     classify(kind), max(1, int(props['MIN_WAIT_NEEDED'])),
                     group_wait, drains)


def access_gap(model, a, b, dep, reg, first, second):
    value = model.gap(dep, reg[0], (a.name, first, a.conditions),
                      (b.name, second, b.conditions))
    # Missing numeric register RAW cells on variable writers use their
    # completion event. The scoreboard verifier checks the claim and wait.
    if value is None and dep == 'TRUE' and a.cls in (WR_SCBD, RD_WR_SCBD) and reg[0] in _TYPES.values():
        return 0
    return value


def access_reason(a, b, dep, reg, first, second):
    return f'{dep}({reg[0]}[{reg[1]}]) {a.name}.{first} -> {b.name}.{second}'


def dependency_graph(ops, model):
    writers, readers = defaultdict(list), defaultdict(list)
    edges = []

    def connect(i, j, dep, reg, first, second):
        value = access_gap(model, ops[i], ops[j], dep, reg, first, second)
        reason = access_reason(ops[i], ops[j], dep, reg, first, second)
        if value is None:
            raise ValueError(f'instructions {i} -> {j}: no latency rule for {reason}')
        edges.append(Gap(i, j, value, reason))

    # The RPC table imposes issue constraints on USETMAXREG even for math
    # operations which never write the architectural return PC. Keep the
    # most recent producer for each distinct applicable numeric latency.
    rpc_issue = {}
    for j, op in enumerate(ops):
        if op.name in model.groups['USETMAXREG_OP']:
            for gap, i in rpc_issue.items():
                edges.append(Gap(i, j, gap, f'TRUE(RPC) {ops[i].name} -> {op.name}'))
        value = model.gap('TRUE', 'RPC', (op.name, 'Rpc', op.conditions),
                          ('USETMAXREG', 'Rpc', frozenset()))
        if value is not None:
            rpc_issue[value] = j

        for reg, roles in op.reads.items():
            for i, previous in writers[reg]:
                for role in roles:
                    connect(i, j, 'TRUE', reg, previous, role)
        for reg, roles in op.writes.items():
            for dep, history in [('OUTPUT', writers), ('ANTI', readers)]:
                for i, previous in history[reg]:
                    for role in roles:
                        connect(i, j, dep, reg, previous, role)
                if reg not in op.partial:
                    history[reg].clear()
            writers[reg].extend((j, role) for role in roles)
        for reg, roles in op.reads.items():
            readers[reg].extend((j, role) for role in roles)
    return edges
