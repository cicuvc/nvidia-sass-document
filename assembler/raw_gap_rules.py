"""Optional word- and operand-specific reductions of numeric fixed register RAW gaps."""
from collections import defaultdict
from dataclasses import dataclass
from graphlib import TopologicalSorter

from .operand import OperandKind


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
_SWIZZLE = {'Ra': ('iswzA',), 'Rb': ('iswzB',), 'Rc': ('iswzC', 'iswzB_as_C')}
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
    keys(mods, {*_FLAGS, 'swizzle'})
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


class RawGapRules:
    def __init__(self, specs, db):
        variants = {v['class']: v['record'] for v in db['variants']}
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
        seen = set()
        for raw in rules:
            keys(raw, ('id', 'producer', 'consumer', 'when', 'gap_cycles', 'evidence'),
                 ('id', 'when', 'gap_cycles', 'evidence'))
            name, gap, when = raw['id'], raw['gap_cycles'], raw['when']
            check(isinstance(name, str) and name and name not in seen, f'invalid or duplicate rule id {name}')
            seen.add(name)
            check(type(gap) is int and gap > 0, f'{name}: expected a positive gap')
            check(strings(raw['evidence']) and raw['evidence'], f'{name}: missing evidence')
            keys(when, ('placement', 'both_unpredicated'), ('placement',))
            check(when['placement'] in ('any', 'adjacent_in_block'), f'{name}: unknown placement')
            unpred = when.get('both_unpredicated', False)
            check(type(unpred) is bool, f'{name}: both_unpredicated requires a boolean')
            rule = Rule(name, gap, when['placement'] == 'adjacent_in_block', unpred)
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
                supported = False
                for vid, fields, operands in select_forms(ep, variants, expanded, self.enums):
                    roles = direct_roles(variants[vid], side)
                    if 'slot' in access:
                        check(isinstance(access['slot'], str), f'{name}: invalid slot')
                        roles.intersection_update([access['slot']])
                    if roles:
                        self.endpoints[vid].append((side, rule, fields, roles, access, operands))
                        supported = True
                check(supported, f'{name}: no direct GPR {side} matches {ep}')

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
                    field = next((f for f in _SWIZZLE.get(slot, ()) if f in declared), None)
                    if not field or field not in slots or self.enums[declared[field]['type']].get(value) != slots[field]:
                        return False
                elif (key in operand.modifiers) != value:
                    return False
            return True

        for side, rule, fields, roles, access, others in candidates:
            if (rule.unpredicated and guarded) or any(slots.get(k) != v for k, v in fields):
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
