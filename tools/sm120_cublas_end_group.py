#!/usr/bin/env python3
"""Survey sm_120 control words in extracted libcublas and libcublasLt cubins."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sassdbg.lift import _elf_sections


def opcode_names():
    db = json.loads((ROOT / 'sm120.json').read_text())
    names = defaultdict(set)
    for variant in db['variants']:
        if not variant['is_alternate']:
            names[variant['opcode']].add(variant['mnemonic'])
    return {code: '/'.join(sorted(group)) for code, group in names.items()}


def survey(directory, output):
    names = opcode_names()
    totals = defaultdict(Counter)
    hist = Counter()
    pairs = Counter()
    examples = {}
    runs = Counter()
    paths = sorted(directory.glob('*.sm_120.cubin'))
    if not paths:
        raise ValueError(f'no sm_120 cubins in {directory}')
    for path in paths:
        lib = path.name.split('.')[0]
        data = path.read_bytes()
        if data[:6] != b'\x7fELF\x02\x01' or data[49] != 120:
            raise ValueError(f'expected sm_120 ELF64: {path}')
        totals[lib]['cubins'] += 1
        for section, code in _elf_sections(data).items():
            if not section.startswith('.text.'):
                continue
            totals[lib]['sections'] += 1
            words = list(struct.iter_unpack('<QQ', code))
            ops = []
            for lo, hi in words:
                opcode = (lo & 4095) | (((hi >> 27) & 1) << 12)
                op = names.get(opcode)
                ops.append(op if op is not None else f'op_{opcode:04x}')
            run = 0
            for i, (lo, hi) in enumerate(words):
                ui = (hi >> 41) & 31
                if ui == 16 or ui > 27:
                    raise ValueError(f'unrecognized usched {ui}: {path} {section}+{16*i:x}')
                op = ops[i]
                if op == 'NOP' and ui == 0:
                    totals[lib]['drain_nops'] += 1
                # Exact predicated-off uniform padding word, verified with cuobjdump.
                if (lo, hi) == (0x000000fffffff290, 0x000ff6000fffe0ff):
                    totals[lib]['w11_false_uiadd3'] += 1
                req = bool((hi >> 52) & 63)
                upper = (hi >> 58) & 7  # overloaded batch_t/reuse
                claim = ((hi >> 46) & 63) != 63
                after = i + 1
                next_req = -1
                next_op = '<end>'
                if after < len(words):
                    next_req = int(bool((words[after][1] >> 52) & 63))
                    next_op = ops[after]
                hist[lib, ui, op, int(req), next_req, upper, int(claim)] += 1
                pairs[ui, op, next_op, next_req] += 1
                if 0 < ui < 16:
                    runs[lib, 'EG', run + 1] += 1
                    run = 0
                elif ui == 0:
                    runs[lib, 'DRAIN', run] += 1
                    run = 0
                else:
                    run += 1
                # A reproducible location for either encoding at each wait.
                key = (lib, ui, next_req)
                if key not in examples:
                    examples[key] = (path.name, section, hex(16*i), op, next_op,
                                     f'{lo:016x}', f'{hi:016x}')
            if run:
                runs[lib, 'section_end', run] += 1
            totals[lib]['instructions'] += len(words)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'coverage.json').write_text(json.dumps(totals, indent=2) + '\n')
    tables = [
        ('controls', 'library usched op req next_req upper claim count', hist),
        ('adjacent', 'usched op next_op next_req count', pairs),
        ('runs', 'library terminator length count', runs),
    ]
    for name, columns, counts in tables:
        with gzip.open(output / (name + '.csv.gz'), 'wt', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(columns.split())
            writer.writerows((*key, count) for key, count in sorted(counts.items()))
    with gzip.open(output / 'examples.csv.gz', 'wt', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow('library usched next_req cubin section pc op next_op lo hi'.split())
        writer.writerows((*key, *row) for key, row in sorted(examples.items()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cubins', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    survey(args.cubins, args.output)
