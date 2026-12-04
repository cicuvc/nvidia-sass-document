"""Bind matched sm_120 instruction operands to physical words and latency connectors."""
from collections import defaultdict
from dataclasses import dataclass

from .operand import OperandKind
from .sass_cfg import CONTROL_FLOW
from .sass_cond import ConditionEvaluator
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
_DEST = {'Rd', 'Rd2', 'URd', 'URd2', 'Pu', 'Pv', 'Pd', 'nPd', 'UPu', 'UPv'}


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
    props = variant['properties']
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
    evaluator = ConditionEvaluator(db, slots)
    preds = variant.get('predicates', {})
    reads, writes = defaultdict(set), defaultdict(set)
    partial = set()
    guarded = inst.pred is not None and (inst.pred != 7 or inst.pred_not)
    if name in ('LDGDEPBAR', 'DEPBAR'):
        # The group controls execute even with a dynamically false @Pg on sm_120.
        guarded = False
    # Unknown conditions conservatively enable the corresponding table entries.
    conditions = set()
    for cond, guard in model.config['conditions'].items():
        enabled = guard['fallback']
        if slots.keys() >= set(guard['slots']):
            enabled = evaluator.evaluate_tristate(guard['expression'])
        if enabled is not False:
            conditions.add(cond)
    conditions = frozenset(conditions)
    for slot in variant['format']['slots']:
        role, typ = slot['name'], slot['type']
        if typ == 'RF':
            raise ValueError(f'{name}: indexed register footprint is dynamic')
        if typ not in _TYPES or (role == 'Pg' and name in ('LDGDEPBAR', 'DEPBAR')):
            continue
        file = _TYPES[typ]
        if role not in slots or model.config['connectors'].get(role) != file:
            raise ValueError(f'{name}: unbound {typ} connector {role}')
        base = slots[role]
        if base == (7 if file in ('PRED', 'UPRED') else 255):
            continue
        target = writes if role in _DEST else reads
        # Pnz is present on both sides of the MIO predicate tables. Preserve
        # both obligations where an explicit live Pnz is supplied.
        targets = (reads, writes) if role == 'Pnz' and name != 'LDGSTS' else (target,)
        count = 1
        if file in ('GPR', 'UGPR'):
            # ILABEL is the width of this exact FORMAT slot (especially a
            # descriptor paired with a separate address). Some variants only
            # supply the ISRC/IDEST predicate named by the latency range.
            ranges = {model.config['endpoints'][e]['roles'][role]
                      for e in model.selectors(name, role, conditions)}
            keys = {f'ILABEL_{role}_SIZE'}
            keys.update(model.config['range_properties'][r] for r in ranges if r)
            if role in ('Rd', 'URd', 'Rd2', 'URd2'):
                keys.add('IDEST2_SIZE' if role.endswith('2') else 'IDEST_SIZE')
            for key in keys & preds.keys():
                bits = evaluator.eval_int(preds[key])
                if bits is None:
                    raise ValueError(f'{name}: unresolved register width {key} for {role}')
                if bits == 0 and target is writes:
                    partial.add((file, base))
                count = max(count, (bits + 31) // 32)
        for word in range(base, base + count):
            reg = (file, word)
            for dest in targets:
                dest[reg].add(role)
            if role == 'Pnz' or (role in _DEST and slots.get('PixMaskU04', 15) != 15):
                partial.add(reg)

    if name in ('P2R', 'R2P', 'UP2UR', 'UR2UP'):
        uniform = name in ('UP2UR', 'UR2UP')
        file, role = ('UPRED', 'UPR_UPRED') if uniform else ('PRED', 'PR_PRED')
        write = name in ('R2P', 'UR2UP')
        # Runtime masks can leave any bit live. MERGE operations also read
        # the old predicate file per the connector-set reader declaration.
        dynamic = any(s['name'] in ('Rb', 'URb') for s in variant['format']['slots'])
        mask = 127 if dynamic else slots.get('Sb', 127)
        for word in range(7):
            key = (file, word)
            reads[key].add(role)
            if write and mask & (1 << word):
                writes[key].add(role)
                if dynamic:
                    partial.add(key)

    if name in model.groups['BRU_OPS']:
        writes['CONTROL', 0].add('Ctl')
    if name in model.groups['CGABAR_READERS']:
        reads['CGABARRIER', 0].add('CgaBar')
    if name in model.groups['CGABAR_WRITERS']:
        writes['CGABARRIER', 0].add('CgaBar')
    if name == 'RPCMOV':
        rpc_read = any(s['name'] == 'Rd' for s in variant['format']['slots'])
        halves = [slots['RpcN']] if 'RpcN' in {s['name'] for s in variant['format']['slots']} else [0, 1]
        for half in halves:
            (reads if rpc_read else writes)['RPC', half].add('Rpc')
    if guarded or any('Pnz' in roles for roles in reads.values()):
        partial.update(writes)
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
