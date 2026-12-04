"""Compile FORMAT and ENCODING into the assembler's private target representation."""
import gzip
import json
from functools import lru_cache
from pathlib import Path
import re

from .sass_format import FormatCompiler

TARGETS = Path(__file__).with_name('targets')
RULES = json.loads((TARGETS / 'encoding.json').read_text())


def compile_field(field, opcode, unit):
    kind, rhs = field['rhs_kind'], field['rhs']
    if kind == 'opcode':
        return ['literal', opcode]
    if kind in ('num', 'star_num'):
        return ['literal', int(rhs.lstrip('*'), 0)]
    rhs = rhs.lstrip('*').strip()
    attr = re.fullmatch(r'(\w+)@(\w+)', rhs)
    if attr and attr[2] in RULES['attributes']:
        return ['default_slot', attr[1] + '_' + RULES['attributes'][attr[2]]]
    convert = re.fullmatch(r'(\w+)\s+convertFloatType\((.*)\)', rhs)
    if convert:
        return ['float', *convert.groups()]
    call = re.fullmatch(r'(\w+)\((.*)\)', rhs)
    if call:
        name, params = call.groups()
        args = [s.strip() for s in params.split(',')]
        if name.startswith('TABLES_'):
            return ['table', name, *args]
        if name in ('ConstBankAddress0', 'ConstBankAddress2'):
            if 'bank' in field['name'].lower():
                return ['scaled_slot', args[0], 1, 31]
            return ['scaled_slot', args[1], unit, 65535]
        if name in ('IDENTICAL', 'VarLatOperandEnc'):
            return [name, *args]
    product = re.fullmatch(r'(\w+) MULTIPLY (\d+) SCALE (\d+)', rhs)
    if product:
        return ['scaled_product', product[1], int(product[2]), int(product[3])]
    if kind in ('slot', 'star_slot') and not call:
        match = re.fullmatch(r'([\w.]+)(?:\s+SCALE\s+(\d+))?', rhs)
        if match:
            if rhs.isdigit():
                return ['literal', int(rhs)]
            if kind == 'star_slot':
                return ['default_slot', match[1]]
            return ['slot', match[1], int(match[2] or 1)]
    return ['unresolved', rhs]


def target_name(db):
    return Path(db.get('meta', {}).get('source', '')).stem.split('_instructions')[0].replace('_', '')


def compile_isa(db):
    arch = target_name(db)
    unit = RULES['constant_offset_units'].get(arch, RULES['default_constant_offset_unit'])
    compiler = FormatCompiler()
    forms = []
    for variant in db['variants']:
        v = dict(variant)
        slots = v['format']['slots']
        groups = compiler._make_operand_groups(slots, v['format']['raw'])
        indexes = {id(s): i for i, s in enumerate(slots)}
        v['operand_groups'] = [[indexes[id(s)] for s in group] for group in groups]
        v['encoding'] = [dict(f, operation=compile_field(f, v['opcode'], unit)) for f in v['encoding']]
        v['format'] = {'slots': slots}
        forms.append(v)
    return {**db, 'isa_schema': 1, 'variants': forms}


@lru_cache
def load_isa(path):
    path = Path(path)
    bundled = TARGETS / path.stem / 'isa.json.gz'
    if bundled.exists():
        with gzip.open(bundled, 'rt') as f:
            db = json.load(f)
        if db['isa_schema'] != 1:
            raise ValueError(f'{bundled}: unsupported ISA schema')
        return db
    return compile_isa(json.loads(path.read_text()))
