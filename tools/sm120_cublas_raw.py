#!/usr/bin/env python3
"""Count static fixed GPR RAW edges in sm_120 nvdisasm -c -lrm wide -hex dumps.

Input filenames: LIBRARY.NUMBER.sm_120.cubin.gz. See the accompanying note
for extraction commands. Output bin 64 of the gap histogram means >=64.
"""
import argparse
from collections import Counter, defaultdict, deque
import csv
from functools import lru_cache
import gzip
import json
from multiprocessing import Pool
from pathlib import Path
import re

from parse_latencies import Latencies

ROOT = Path(__file__).resolve().parents[1]
ROWS = ('FXU_WITHOUT_DUALALU', 'DUALALU_OPS', 'FMAI_WITHOUT_VIADD',
        'OP_VIADD', 'IMAD_OP', 'FP16_OPS', 'HMMA_QMMA_OP', 'IMMA_OP')
INST = re.compile(rb'/\*([0-9a-f]+)\*/\s+(.*?)\s*;\s*/\* (0x[0-9a-f]+) \*/')
HIGH = re.compile(rb'/\* (0x[0-9a-f]+) \*/')
ACCESS = re.compile(rb'[vx^]')
REGISTER = re.compile(rb'\d+')
WITNESSES = {('IADD', 'IADD'), ('IADD3', 'IADD3'), ('IADD3', 'IADD'),
             ('IADD', 'IADD3'), ('FFMA', 'FFMA'), ('FFMA', 'IADD3'),
             ('IMAD', 'IMAD'), ('IMAD.WIDE', 'IMAD'), ('HFMA2', 'HFMA2'),
             ('HMMA', 'HMMA'), ('IMMA', 'IMMA'), ('QMMA', 'QMMA')}


def initialize():
    global opcodes, groups, cells, uniform
    db = json.loads((ROOT / 'sm120.json').read_text())
    lat = Latencies(ROOT / 'sm120_latencies.txt')
    uniform = lat.sets['udp_pipe'] - {
        'USETMAXREG', 'USETSHMSZ', 'UGETNEXTWORKID', 'UMEMSETS', 'UVIRTCOUNT',
    }
    excluded = (lat.sets['fe_pipe'] - {'NOP'}) | lat.sets['cbu_pipe']
    groups = {op: group for group in ROWS for op in lat.sets[group]}
    opcodes = defaultdict(set)
    for v in db['variants']:
        if not v['is_alternate']:
            fixed = v['properties'].get('INSTRUCTION_TYPE') == 'INST_TYPE_COUPLED_MATH'
            op = v['mnemonic']
            opcodes[v['opcode']].add((op, fixed and op not in excluded))
    # nvdisasm gives the registers, not their connector names. A lookup without
    # a connector is valid only when all relevant column values agree.
    table = next(t for t in lat.tables if (t['dep'], t['res']) == ('TRUE', 'GPR'))
    cells = {}
    for p, _, values in table['rows']:
        for (c, _), value in zip(table['cols'], values, strict=True):
            if p in ROWS and c in ROWS:
                assert cells.setdefault((p, c), int(value)) == int(value)


@lru_cache(maxsize=None)
def classify(opcode, printed):
    """Identify the encoded instruction even when nvdisasm prints an alias."""
    base, *mods = printed.split('.')
    forms = opcodes.get(opcode, set())
    named = {(op, fixed) for op, fixed in forms if op == base}
    choices = named or forms
    if not choices or not all(fixed for _, fixed in choices):
        return None
    kinds = {groups.get(op) for op, _ in choices}
    if len(kinds) != 1:
        return None
    group = next(iter(kinds))
    if group is None and not all(op in uniform for op, _ in choices):
        return None
    # Keep wide arithmetic and IMAD pseudo-operations out of the scalar LO bin.
    form = base
    if base == 'IMAD' and mods and mods[0] in {'WIDE', 'HI', 'SHL', 'MOV', 'IADD'}:
        form += '.' + mods[0]
    elif '64' in mods or 'U64' in mods or 'S64' in mods:
        form += '.64'
    elif base in {'HADD2', 'HFMA2', 'HMUL2'} and 'F32' in mods:
        form += '.F32'
    return form, group


def scan(path):
    totals = Counter(cubins=1)
    hist = Counter()
    examples = {}
    short = []
    recent = deque(maxlen=3)
    last = {}
    pos = 0
    group_ends = 0
    one_cycle_group_ends = 0
    prev = -16
    columns = None
    gpr_field = None
    section = None
    target_seen = False
    library = path.name.split('.')[0]
    with gzip.open(path, 'rb') as stream:
        for line in stream:
            s = line.lstrip()
            if s.startswith(b'.target'):
                if s.split()[1] != b'sm_120':
                    raise ValueError((path, s))
                target_seen = True
            elif s.startswith(b'/*'):
                m = INST.match(s)
                if not m:
                    raise ValueError((path, s[:140]))
                pc = int(m[1], 16)
                asm = m[2]
                lo = int(m[3], 16)
                high = next(stream).lstrip()
                hi = int(HIGH.match(high)[1], 16)
                totals['instructions'] += 1
                if pc != prev + 16:
                    last.clear()
                prev = pc
                # Wait requests on the producer precede issue. They still
                # invalidate edges arriving at that producer as a consumer.
                req = (hi >> 52) & 63
                if req:
                    last.clear()
                if asm.startswith(b'@') or columns is None:
                    last.clear()
                    continue
                op = asm.split(None, 1)[0].decode()
                kind = classify((lo & 0xfff) | ((hi >> 27 & 1) << 12), op)
                if kind is None:
                    last.clear()
                    continue
                form, group = kind
                totals['window_instructions'] += 1
                usched = (hi >> 41) & 31
                stall = usched & 15
                rhs = high.partition(b'//')[2]
                if gpr_field is None or not rhs.lstrip().startswith(b'|'):
                    last.clear()
                    continue
                chart = rhs.split(b'|')[gpr_field]
                writers = []
                parents = {}
                for mark in ACCESS.finditer(chart):
                    reg = columns[mark.start()]
                    if mark[0] != b'^' and reg in last and group:
                        parent = last[reg]
                        parents.setdefault(parent[0], (parent, reg))
                    if mark[0] != b'v':
                        writers.append(reg)
                for parent, reg in parents.values():
                    ppc, ppos, pname, pg, pstall, pasm, preq, plo, phi, peg, peg1 = parent
                    gap = pos - ppos
                    adj = pc == ppc + 16
                    limit = cells[pg, group]
                    hist[pname, form, limit, int(adj), pstall, min(gap, 64),
                         int((phi >> 45 & 1) == 0), min(group_ends - peg, 64),
                         min(one_cycle_group_ends - peg1, 64)] += 1
                    if adj and not preq:
                        totals['adj_both_req0_edges'] += 1
                        totals['adj_both_req0_below_table'] += int(gap < limit)
                    if adj and gap <= 3:
                        short.append((path.name, section, hex(ppc), pasm.decode(),
                                      asm.decode(), reg, gap, limit, hex(plo), hex(phi),
                                      hex(lo), hex(hi)))
                    if (not adj and pname == form == 'FFMA' and gap == 4 and
                            pstall == 1 and not preq and 32 <= pc - ppc <= 64):
                        key = (pname, form, 'filled')
                        if key not in examples:
                            between = [(hex(qpc), qasm.decode(), qs) for qpc, qasm, qs
                                       in recent if ppc < qpc < pc]
                            examples[key] = [path.name, section, hex(ppc), pasm.decode(),
                                             hex(pc), asm.decode(), reg, limit, between]
                    if adj and not preq and (pname, form) in WITNESSES:
                        key = (pname, form, str(gap))
                        if key not in examples:
                            examples[key] = [path.name, section, hex(ppc), pasm.decode(),
                                             hex(pc), asm.decode(), reg, limit]
                if not (1 <= usched <= 15 or 17 <= usched <= 27):
                    last.clear()
                    continue
                if group:
                    writer = (pc, pos, form, group, stall, asm, req, lo, hi,
                              group_ends, one_cycle_group_ends)
                    for reg in writers:
                        last[reg] = writer
                else:
                    for reg in writers:
                        last.pop(reg, None)
                recent.append((pc, asm, stall))
                pos += stall
                group_ends += usched <= 15
                one_cycle_group_ends += usched == 1
            elif s.startswith(b'.section\t.text.'):
                section = s.split(b'.text.', 1)[1].split(b',', 1)[0].decode()
                totals['text_sections'] += 1
                last.clear()
                columns = None
                gpr_field = None
            elif s.startswith(b'// |'):
                fields = s.split(b'|')
                if b'GPR' in (f.strip() for f in fields):
                    gpr_field = next(i for i, f in enumerate(fields) if f.strip() == b'GPR')
                elif gpr_field is not None and len(fields) > gpr_field and b'#' in fields[gpr_field]:
                    columns = {m.end() - 1: int(m[0])
                               for m in REGISTER.finditer(fields[gpr_field])}
            elif s and s.split(None, 1)[0].endswith(b':'):
                last.clear()
    if not target_seen or bool(totals['text_sections']) != bool(totals['instructions']):
        raise ValueError(f'{path}: inconsistent sm_120 text sections and instructions')
    if not totals['text_sections']:
        totals['cubins_without_text'] += 1
    return library, totals, hist, examples, short


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dumps', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('-j', type=int, default=8)
    args = parser.parse_args()
    files = sorted(args.dumps.glob('*.sm_120.cubin.gz'), key=lambda f: -f.stat().st_size)
    if not files:
        parser.error('no sm_120 disassemblies found')
    totals = defaultdict(Counter)
    hist = defaultdict(Counter)
    examples = defaultdict(dict)
    short = []
    with Pool(args.j, initializer=initialize) as pool:
        for lib, counts, bins, sample, short_sites in pool.imap_unordered(scan, files):
            short.extend(short_sites)
            totals[lib].update(counts)
            hist[lib].update(bins)
            for key, loc in sample.items():
                if key not in examples[lib] or loc < examples[lib][key]:
                    examples[lib][key] = loc
    args.output.mkdir(parents=True, exist_ok=True)
    with gzip.open(args.output / 'histogram.csv.gz', 'wt') as f:
        writer = csv.writer(f)
        writer.writerow(('library', 'producer', 'consumer', 'table', 'adjacent',
                         'producer_stall', 'encoded_gap_cap64', 'producer_eg',
                         'eg_count_cap64', 'w1eg_count_cap64', 'edges'))
        for lib in sorted(hist):
            for key, count in sorted(hist[lib].items()):
                writer.writerow((lib, *key, count))
    with gzip.open(args.output / 'short_adjacent.csv.gz', 'wt') as f:
        writer = csv.writer(f)
        writer.writerow(('cubin', 'section', 'producer_pc', 'producer', 'consumer',
                         'one_shared_gpr', 'stall', 'table', 'producer_lo', 'producer_hi',
                         'consumer_lo', 'consumer_hi'))
        writer.writerows(sorted(short))
    (args.output / 'counts.json').write_text(json.dumps(totals, indent=2, sort_keys=True) + '\n')
    with gzip.open(args.output / 'examples.jsonl.gz', 'wt') as f:
        for lib in sorted(examples):
            for key, loc in sorted(examples[lib].items()):
                f.write(json.dumps([lib, *key, *loc]) + '\n')


if __name__ == '__main__':
    main()
