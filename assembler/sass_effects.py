"""Physical resource effects shared by the sm120 checker and scheduler."""
from collections import defaultdict

from .sass_cond import ConditionEvaluator
from .scheduling_profile import PROFILE


def uses_execution_predicate(mnemonic):
    return 'unconditional_group' not in PROFILE.protocols.get(mnemonic, ())


def physical_effects(inst, match, db, model, strict=True):
    variant, slots = match.variant, match.slot_map
    name = variant["mnemonic"]
    preds = match.description["widths"] if match.description else variant.get("predicates", {})
    evaluator = ConditionEvaluator(db, slots)
    reads, writes = defaultdict(set), defaultdict(set)
    partial = set()
    guarded = inst.pred is not None and (inst.pred != 7 or inst.pred_not)
    unconditional_group = not uses_execution_predicate(name)
    if unconditional_group:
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
    if "record" in variant:
        from .catalog_v2 import resolve_effect_roles, sm120_backend
        if "profile" not in db:
            # Low-level depcheck callers may supply their independent ISA database.
            db = sm120_backend()[0].db
        _, _, partial, reads, writes = resolve_effect_roles(
            variant["record"], slots, db["profile"], db, variant,
            ranges=match.inputs.get("dynamic_register_range"), guarded=guarded, strict=strict)
        if unconditional_group:
            for key in list(reads):
                reads[key].discard("Pg")
                if not reads[key]:
                    del reads[key]
        return reads, writes, partial, guarded, conditions
    indexed = any(s['type'] == 'RF' for s in variant['format']['slots'])
    if indexed and strict:
        raise ValueError(f'{name}: indexed register footprint is dynamic')
    for operand in match.physical_operands:
        role, file = operand['slot'], operand['file']
        if role == 'Pg' and unconditional_group:
            continue
        if role not in slots and not strict:
            continue
        if role not in slots or (strict and model.config['connectors'].get(role) != file):
            raise ValueError(f'{name}: unbound connector {role}')
        base = slots[role]
        if base == (7 if file in ('PRED', 'UPRED') else 255):
            continue
        target = writes if operand['access'] == 'write' and not (indexed and role == 'URd') else reads
        # Pnz is present on both sides of the MIO predicate tables. Preserve
        # both obligations where an explicit live Pnz is supplied.
        targets = (reads, writes) if operand['access'] == 'read_write' else (target,)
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
            if not ranges and role in ('Ra', 'Rb', 'Rc', 'Re'):
                keys.add(f'ISRC_{role[1].upper()}_SIZE')
            for key in keys & preds.keys():
                bits = evaluator.eval_int(preds[key])
                if bits is None:
                    if not strict:
                        continue
                    raise ValueError(f'{name}: unresolved register width {key} for {role}')
                if bits == 0 and target is writes:
                    partial.add((file, base))
                count = max(count, (bits + 31) // 32)
        for word in range(base, base + count):
            reg = (file, word)
            for dest in targets:
                dest[reg].add(role)
            if role == 'Pnz' or (target is writes and slots.get('PixMaskU04', 15) != 15):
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
            if name != 'P2R' or mask & (1 << word):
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
    return reads, writes, partial, guarded, conditions
