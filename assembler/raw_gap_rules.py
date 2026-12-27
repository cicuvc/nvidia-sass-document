"""Optional word- and operand-specific reductions of numeric register RAW gaps."""
from collections import defaultdict
from dataclasses import dataclass
from graphlib import TopologicalSorter
from types import MappingProxyType

from .operand import OperandKind, SWIZZLE_FIELDS
from .sass_depcheck import BRU, COUPLED, RD_SCBD, RD_WR_SCBD, classify


def check(ok, message):
    if not ok:
        raise ValueError(f'RAW gap profile: {message}')


def keys(obj, allowed, required=()):
    check(isinstance(obj, dict), f'expected object, got {obj!r}')
    check(not obj.keys() - set(allowed), f'unknown keys {obj.keys() - set(allowed)}')
    check(set(required) <= obj.keys(), f'missing keys {set(required) - obj.keys()}')


def strings(items):
    return isinstance(items, list) and all(isinstance(s, str) and s for s in items)


_FLAGS = {'negate': 'negated', 'absolute': 'absolute', 'invert': 'invert'}
_CONTROL = {'batch_t', 'usched_info', 'req', 'req_bit_set', 'src_rel_sb', 'dst_wr_sb'}
_FILES = {
    OperandKind.REG: 'GPR',
    OperandKind.UREG: 'UGPR',
    OperandKind.PRED: 'PRED',
    OperandKind.UPRED: 'UPRED',
}


@dataclass(frozen=True)
class RegisterOperand:
    file: str
    width: int | None
    modifiers: frozenset


def register_operands(inst, match):
    """Keep the selected operand widths and source spelling for RAW rule matching."""
    registers = {}
    for group, operand, width in zip(match.operand_groups, inst.operands, match.op_sizes, strict=True):
        if operand.kind in _FILES:
            slot = next(s['name'] for s in group if not s['modifier'])
            flags = frozenset(key for key, attr in _FLAGS.items() if getattr(operand, attr))
            registers[slot] = RegisterOperand(_FILES[operand.kind], width, flags)
    return registers


def validate_modifiers(mods):
    keys(mods, {*_FLAGS, 'swizzle', 'predicate_not'})
    for name, value in mods.items():
        if name == 'swizzle':
            check(isinstance(value, str) and value, 'swizzle requires a target enum spelling')
        else:
            check(type(value) is bool, f'{name} requires a boolean')


@dataclass(frozen=True)
class Rule:
    id: str
    gap: int
    adjacent: bool
    unpredicated: bool
    decoupled: bool = False


def select_forms(term, variants, expanded, enums):
    """Resolve one union member to variant IDs and typed, conjunctive tests."""
    if 'set' in term:
        check(isinstance(term['set'], str) and term['set'] in expanded, f'unknown set {term["set"]}')
        choices = expanded[term['set']]
    elif 'variant' in term:
        name = term['variant']
        check(isinstance(name, str) and name in variants, f'unknown variant {name}')
        choices = [(name, (), ())]
    else:
        choices = [(k, (), ()) for k, v in variants.items()
                   if 'mnemonic' not in term or v['mnemonic'] == term['mnemonic']]
    fields = term.get('fields', {})
    check(isinstance(fields, dict), 'fields requires an object')
    check(not any(k in _CONTROL or k.startswith('reuse_') for k in fields),
          'schedule fields cannot select a RAW gap')
    operands = term.get('operands', {})
    check(isinstance(operands, dict), 'operands requires an object')
    for o in operands.values():
        keys(o, ('modifiers',), ('modifiers',))
        validate_modifiers(o['modifiers'])
    result = []
    for name, inherited, others in choices:
        slots = variants[name]['slots']
        if not (fields.keys() | operands.keys()) <= slots.keys():
            continue
        tests = []
        for k, value in fields.items():
            if isinstance(value, str):
                value = enums.get(slots[k]['type'], {}).get(value)
                if value is None:
                    break
            check(type(value) is int, f'{k}: expected integer or enum spelling')
            tests.append((k, value))
        else:
            result.append((name, inherited + tuple(tests), others + tuple(operands.items())))
    check(result, f'no catalog form matches {term}')
    return result


def direct_roles(record, side):
    """Indexed and implicit effects have no unique direct operand and word offset."""
    direction = 'write' if side == 'producer' else 'read'
    roles = set()
    for effect in record['effects']:
        place = effect['place']
        if (effect['access'] not in (direction, 'read_write') or
                place['file'] not in set(_FILES.values())):
            continue
        if place['kind'] == 'range' and isinstance(place['base'], dict):
            slot = place['base'].get('slot')
            if slot in effect['connectors']:
                roles.add(slot)
    return roles


def _negated_predicate(slots, operands=()):
    # Data predicate negation is encoded outside the slot named by a field
    # test. Keep !PT and !Pp out of rules for the plain forms. The guard
    # itself can have either polarity when it is the selected consumer.
    # Allow a producer's explicit predicate_not match (e.g. FMNMX !PT).
    # The normal operand checks still verify the file, slot and inversion.
    return any(k.endswith('_not') and k not in ('Pg_not', 'UPg_not') and v
               and not any(k == slot + '_not' and spec['modifiers'].get('predicate_not')
                           for slot, spec in operands)
               for k, v in slots.items())


def _readonly(value):
    """Snapshot the nested endpoint predicates before sharing a compiled profile."""
    if isinstance(value, dict):
        return MappingProxyType({k: _readonly(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(map(_readonly, value))
    if isinstance(value, set):
        return frozenset(value)
    return value  # scalar or frozen Rule


class RawGapRules:
    def __init__(self, specs, db):
        variants = {v['class']: v['record'] for v in db['variants']}
        classes = None
        self.enums = db['enums']
        sets, rules = {}, []
        for spec in specs:
            keys(spec, ('format', 'target', 'instruction_sets', 'rules'), ('format', 'target', 'rules'))
            check(spec['format'] == 'sass-raw-gap-rules-v1' and spec['target'] == 'sm120',
                  'unsupported format or target')
            aliases = spec.get('instruction_sets', {})
            check(isinstance(aliases, dict), 'instruction_sets requires an object')
            for name, members in aliases.items():
                check(name not in sets or sets[name] == members, f'conflicting set {name}')
                sets[name] = members
            check(isinstance(spec['rules'], list), 'rules requires an array')
            rules.extend(spec['rules'])
        expanded = {}
        refs = {}
        for name, members in sets.items():
            check(isinstance(members, list) and members, f'empty or invalid set {name}')
            for member in members:
                keys(member, ('variant', 'mnemonic', 'set', 'fields', 'operands'))
                check(len(member.keys() & {'variant', 'mnemonic', 'set'}) == 1,
                      f'{name}: expected one selector per member')
            refs[name] = [m['set'] for m in members if 'set' in m]
            check(all(isinstance(s, str) and s in sets for s in refs[name]), f'{name}: unknown set')

        for name in TopologicalSorter(refs).static_order():
            expanded[name] = [entry for member in sets[name] for entry in select_forms(member, variants, expanded, self.enums)]

        self.endpoints = defaultdict(list)
        self.decoupled_reads = defaultdict(list)
        seen = set()
        for raw in rules:
            keys(raw, ('id', 'producer', 'consumer', 'when', 'gap_cycles', 'evidence'),
                 ('id', 'when', 'gap_cycles', 'evidence'))
            name, gap, when = raw['id'], raw['gap_cycles'], raw['when']
            check(isinstance(name, str) and name and name not in seen, f'invalid or duplicate rule id {name}')
            seen.add(name)
            check(type(gap) is int and gap > 0, f'{name}: expected a positive gap')
            check(strings(raw['evidence']) and raw['evidence'], f'{name}: missing evidence')
            keys(when, ('placement', 'both_unpredicated', 'consumer_kind'), ('placement',))
            check(when['placement'] in ('any', 'adjacent_in_block'), f'{name}: unknown placement')
            unpred = when.get('both_unpredicated', False)
            check(type(unpred) is bool, f'{name}: both_unpredicated requires a boolean')
            kind = when.get('consumer_kind', 'coupled')
            check(kind in ('coupled', 'decoupled'), f'{name}: unknown consumer_kind')
            rule = Rule(name, gap, when['placement'] == 'adjacent_in_block', unpred, kind == 'decoupled')
            if rule.decoupled and classes is None:
                classes = {v['class']: classify(v['properties']['INSTRUCTION_TYPE']) for v in db['variants']}
            for side in ('producer', 'consumer'):
                ep = raw.get(side, {})
                keys(ep, ('variant', 'mnemonic', 'set', 'fields', 'access', 'operands'))
                check(len(ep.keys() & {'variant', 'mnemonic', 'set'}) <= 1, f'{name}: ambiguous endpoint')
                access = ep.get('access', {})
                keys(access, ('slot', 'word', 'width_bits', 'modifiers'))
                for k, minimum in [('word', 0), ('width_bits', 1)]:
                    if k in access:
                        check(type(access[k]) is int and access[k] >= minimum, f'{name}: invalid {k}')
                if 'word' in access and 'width_bits' in access:
                    check(32 * access['word'] < access['width_bits'], f'{name}: word outside operand width')
                validate_modifiers(access.get('modifiers', {}))
                if rule.decoupled:
                    check(rule.adjacent and 'variant' in ep and access.keys() == {'slot', 'width_bits'},
                          f'{name}: decoupled rules need adjacent exact variants, slots and widths')
                    if side == 'consumer':
                        check('operands' not in ep, f'{name}: decoupled consumer takes field tests only')
                        guard = access['slot'] in ('Pg', 'UPg')
                        check(guard != unpred, f'{name}: only guard reads may be predicated')
                supported = False
                for vid, fields, operands in select_forms(ep, variants, expanded, self.enums):
                    if rule.decoupled:
                        allowed = (COUPLED,) if side == 'producer' else (BRU, RD_SCBD, RD_WR_SCBD)
                        check(classes[vid] in allowed, f'{name}: invalid {side} class for decoupled rule')
                    roles = direct_roles(variants[vid], side)
                    if 'slot' in access:
                        check(isinstance(access['slot'], str), f'{name}: invalid slot')
                        roles.intersection_update([access['slot']])
                    if roles:
                        if rule.decoupled and side == 'consumer':
                            self.decoupled_reads[vid].append((rule, fields, access))
                        else:
                            self.endpoints[vid].append((side, rule, fields, roles, access, operands))
                        supported = True
                check(supported, f'{name}: no direct register {side} matches {ep}')

    def freeze_tables(self):
        self.endpoints = _readonly(self.endpoints)
        self.decoupled_reads = _readonly(self.decoupled_reads)
        self.enums = _readonly(self.enums)

    def bind(self, variant, slots, registers, guarded):
        """Pre-match each endpoint once, before building linear or CFG edges."""
        result = defaultdict(set)
        candidates = self.endpoints.get(variant['class'], ())
        if not candidates:
            return result
        declared = variant['record']['slots']

        def matches(slot, modifiers):
            if slot not in registers:
                return False
            operand = registers[slot]
            for key, value in modifiers.items():
                if key == 'swizzle':
                    field = next((f for f in SWIZZLE_FIELDS.get(slot, ()) if f in declared), None)
                    if not field or field not in slots or self.enums[declared[field]['type']].get(value) != slots[field]:
                        return False
                elif key == 'predicate_not':
                    # !P and !PT use a slot-specific inversion bit, distinct
                    # from arithmetic negation and bitwise input complement.
                    if operand.file not in ('PRED', 'UPRED') or bool(slots.get(slot + '_not')) != value:
                        return False
                elif (key in operand.modifiers) != value:
                    return False
            return True

        for side, rule, fields, roles, access, others in candidates:
            if (rule.unpredicated and guarded) or any(slots.get(k) != v for k, v in fields):
                continue
            if rule.decoupled and (guarded or _negated_predicate(slots, others)):
                continue
            if not all(matches(slot, m['modifiers']) for slot, m in others):
                continue
            for slot in roles:
                if not matches(slot, access.get('modifiers', {})):
                    continue
                operand = registers[slot]
                width, file = operand.width, operand.file
                if file in ('PRED', 'UPRED'):
                    width = 1
                if width is None or ('width_bits' in access and width != access['width_bits']):
                    continue
                for word in range((width + 31) // 32):
                    if 'word' not in access or word == access['word']:
                        result[side, slot, file, slots[slot] + word].add(rule)
        return result

    def bind_decoupled(self, variant, slots, reads, guarded):
        """Bind explicitly selected direct reads, including address pairs and Pg.

        Only the consumer of a numeric register RAW can bind here. No
        variable writer, completion event or implicit effect is eligible.
        """
        candidates = self.decoupled_reads.get(variant['class'])
        if not candidates or _negated_predicate(slots):
            return None
        result = defaultdict(set)
        for rule, fields, access in candidates:
            slot = access['slot']
            if guarded != (slot in ('Pg', 'UPg')) or any(slots.get(k) != v for k, v in fields):
                continue
            words = sorted(word for word, roles in reads.items() if slot in roles)
            if not words or slot not in slots:
                continue
            file = words[0][0]
            width = (1 if file in ('PRED', 'UPRED') else 32) * len(words)
            expected = [(file, slots[slot] + j) for j in range(len(words))]
            if width != access['width_bits'] or words != expected:
                continue
            for file, index in words:
                result['consumer', slot, file, index].add(rule)
        return result
