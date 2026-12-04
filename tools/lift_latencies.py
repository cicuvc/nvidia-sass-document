"""Lift dependency tables from an nvdisasm latency dump to assembler JSON."""
import argparse
import json
import re
from pathlib import Path


ENDPOINT = r'(\w+)(?:\[(\w+)\])?(?:`\{([^}]*)\})?'
SECTION = re.compile(r'^(OPERATION SETS|CONNECTOR SETS|CONNECTOR CONDITIONS|CONNECTOR NAMES?|'
                     r'(?:HARD )?RESOURCE|TABLE_\w+\(\w+\)|PIPELINE RESOURCE|OPERATION PIPELINE RESOURCES)', re.M)


def tokens(pattern, expr):
    """Require complete consumption, so an unknown operator cannot disappear."""
    pos = 0
    for match in re.finditer(pattern, expr):
        if expr[pos:match.start()].strip():
            raise ValueError(f'unrecognized latency syntax: {expr[pos:match.start()]}')
        yield match
        pos = match.end()
    if expr[pos:].strip():
        raise ValueError(f'unrecognized latency syntax: {expr[pos:]}')


def lift(source):
    groups, endpoints, conditions, defaults, tables = {}, {}, {}, {}, []
    connector_files = {}
    selectors = {}

    def endpoint(term):
        if term in selectors:
            return selectors[term]
        match = re.fullmatch(ENDPOINT, term)
        if not match:
            raise ValueError(f'invalid latency endpoint {term}')
        group, cond, roles = match.groups()
        if group not in groups or (cond and cond not in conditions):
            raise ValueError(f'unknown latency selector {term}')
        bindings = {}
        for role in (roles or '').split(','):
            if role.strip():
                binding = re.fullmatch(r'(\w+)(?:\s+@(\w+))?', role.strip())
                if not binding:
                    raise ValueError(f'invalid connector binding {role}')
                name, size = binding.groups()
                if name not in connector_files or (size and size not in conditions):
                    raise ValueError(f'unknown connector or range {role}')
                bindings[name] = size or None
        key = (group, cond, tuple(bindings.items()))
        if key not in endpoints:
            endpoints[key] = f'e{len(endpoints)}'
            endpoint_defs[endpoints[key]] = dict(group=group, condition=cond, roles=bindings)
        return [endpoints[key]]

    endpoint_defs = {}
    sections = list(SECTION.finditer(source))
    for i, section in enumerate(sections):
        kind = section[0]
        body = source[section.end():sections[i+1].start() if i+1 < len(sections) else None].strip()
        if kind.startswith('PIPELINE RESOURCE') or kind == 'OPERATION PIPELINE RESOURCES':
            continue
        if kind.startswith('TABLE_'):
            dep, resource = re.fullmatch(r'TABLE_(\w+)\((\w+)\)', kind).groups()
            header, matrix = re.fullmatch(r':(.*?)=\s*\{(.*)\}\s*;', body, re.S).groups()
            columns = [endpoint(m[0]) for m in tokens(ENDPOINT, header)]
            rows = []
            for line in matrix.strip().splitlines():
                if not line.strip():
                    continue
                row, cells = line.split(':')
                values = []
                for v in cells.split():
                    if not re.fullmatch(r'\d+|ORDERED_ZERO|HARD\(\d+\)|-', v):
                        raise ValueError(f'{kind}: unknown latency {v}')
                    values.append(int(v) if v.isdecimal() else v)
                if len(values) != len(columns) and not (resource == 'SCOREBOARD' and len(values) < len(columns)):
                    raise ValueError(f'{kind} row width: {line}')
                rows.append(dict(endpoints=endpoint(row.strip()), values=values))
            tables.append(dict(dependency=dep, resource=resource, columns=columns, rows=rows))
            continue
        for stmt in body.split(';'):
            stmt = stmt.strip()
            if not stmt:
                continue
            if kind.endswith('RESOURCE'):
                resource = stmt.split('(')[0].split()[0]
                defaults[resource] = dict(re.findall(r'DEFAULT_(\w+)=([^\s;]+)', stmt))
            elif kind.startswith('CONNECTOR NAME'):
                names, resource = stmt.split(':')
                for name in re.sub(r'\{[^}]*\}', '', names).split(','):
                    connector_files[name.strip()] = resource.strip()
            else:
                name, expr = (s.strip() for s in stmt.split('=', 1))
                if kind == 'CONNECTOR CONDITIONS':
                    conditions[name] = expr
                elif kind == 'CONNECTOR SETS':
                    selectors[name] = [e for term in expr.split('+') for e in endpoint(term.strip())]
                else:
                    # Named references remain editable, including set subtraction.
                    terms = tokens(r'([+-]?)\s*(\{[^}]+\}|\w+)', expr)
                    groups[name] = []
                    for match in terms:
                        sign, term = match.groups()
                        if term.startswith('{'):
                            members = term[1:-1].replace(' ', '').split(',')
                            groups[name].append([sign or '+', [s.strip() for s in members if s.strip()]])
                        elif term in groups:
                            groups[name].append([sign or '+', term])
                        else:
                            raise ValueError(f'{name} references unknown operation set {term}')
    range_properties = {}
    guards = {}
    for name, expr in conditions.items():
        if name.endswith('Range'):
            fields = set(re.findall(r'MD_PRED\((\w+)\)', expr))
            formula = re.sub(r'MD_PRED\(\w+\)', 'X', ''.join(expr.split()))
            if len(fields) != 1 or formula != '(((((X)>=(1))?(X):(1))-1)>>5)+1':
                raise ValueError(f'unsupported range {name}: {expr}')
            range_properties[name] = fields.pop()
        else:
            match = re.fullmatch(r'\((.*)\s+_OR_\s+([01])\)', expr)
            if not match:
                raise ValueError(f'unknown connector condition {name}: {expr}')
            inner, fallback = match.groups()
            guards[name] = dict(expression=inner, slots=sorted(set(re.findall(r'\b[a-z]\w*', inner))),
                                fallback=bool(int(fallback)))
    return dict(version=1, groups=groups, connectors=connector_files, conditions=guards,
                range_properties=range_properties, defaults=defaults,
                endpoints=endpoint_defs, tables=tables)


def render(config):
    # Keep each selector and each matrix row on one line for reviewable diffs.
    pieces = []
    for key, value in config.items():
        if isinstance(value, dict):
            body = ',\n'.join('    ' + json.dumps(k) + ': ' + json.dumps(v) for k, v in value.items())
            encoded = '{\n' + body + '\n  }'
        elif key == 'tables':
            sections = []
            for table in value:
                fields = json.dumps({k: v for k, v in table.items() if k != 'rows'})[:-1]
                rows = ',\n'.join('      ' + json.dumps(r) for r in table['rows'])
                sections.append('    ' + fields + ', "rows": [\n' + rows + '\n    ]}')
            encoded = '[\n' + ',\n'.join(sections) + '\n  ]'
        else:
            encoded = json.dumps(value)
        pieces.append('  ' + json.dumps(key) + ': ' + encoded)
    return '{\n' + ',\n'.join(pieces) + '\n}\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.write_text(render(lift(args.source.read_text())))
