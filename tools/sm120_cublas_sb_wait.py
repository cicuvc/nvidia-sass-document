"""Survey the first matching req after each physical SB claim in native sm_120 ELF text."""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
import struct

from parse_latencies import Latencies
from sm120_cublas_end_group import ROOT, _elf_sections, opcode_names


def survey(directory, output):
    names = opcode_names()
    boundaries = Latencies(ROOT / 'sm120_latencies.txt').sets['cbu_pipe'] | {'DEPBAR'}
    counts, depbars, totals = Counter(), Counter(), Counter()
    examples, depbar_examples = {}, {}
    paths = sorted(directory.glob('*.sm_120.cubin'))
    if not paths:
        raise ValueError('no sm_120 cubins')
    for path in paths:
        lib = path.name.split('.')[0]
        data = path.read_bytes()
        if data[:6] != b'\x7fELF\x02\x01' or data[49] != 120:
            raise ValueError(f'expected sm_120 ELF64: {path}')
        totals[lib, 'cubins'] += 1
        for section, code in _elf_sections(data).items():
            if not section.startswith('.text.'):
                continue
            totals[lib, 'text_sections'] += 1
            words = list(struct.iter_unpack('<QQ', code))
            totals[lib, 'words'] += len(words)
            waits = [None] * 6
            operands = {}
            clock = egs = 0
            for i in range(len(words) - 1, -1, -1):
                lo, hi = words[i]
                op = names.get((lo & 4095) | (hi >> 27 & 1) << 12, 'unknown')
                ui = hi >> 41 & 31
                stall = ui & 15
                eg = int(0 < ui < 16)
                if ui == 0 or any(name in boundaries for name in op.split('/')):
                    waits = [None] * 6
                    operands.clear()
                clock -= stall
                egs -= eg
                for field, sb in (('wr', hi >> 46 & 7), ('rd', hi >> 49 & 7)):
                    if sb == 7:
                        continue
                    if sb >= 6:
                        raise ValueError((path, section, i, field, sb))
                    totals[lib, field + '_claims'] += 1
                    if sb in operands:
                        j, at, threshold = operands[sb]
                        depbars[lib, op, field, threshold, min(at-clock, 16),
                                min(j-i, 16), stall, eg] += 1
                        if at - clock == 1:
                            depbar_examples.setdefault((op, field, threshold),
                                                       (path.name, section, hex(i*16), hex(j*16), sb))
                    if (i + 1 < len(words) and stall == 1 and
                            words[i + 1][1] >> (52 + sb) & 1):
                        totals[lib, field + '_adjacent_' + ('W1EG' if eg else 'W1')] += 1
                    if waits[sb] is None:
                        continue
                    j, target_clock, target_egs = waits[sb]
                    gap = target_clock - clock
                    key = (lib, op, field, min(gap, 16), min(j-i, 16), stall, eg,
                           int(target_egs != egs), int(0 < (words[j][1] >> 41 & 31) < 16))
                    counts[key] += 1
                    if gap <= 2:
                        examples.setdefault((op, field, gap, j-i, eg),
                                            (path.name, section, hex(i*16), hex(j*16), sb))
                if op == 'DEPBAR':
                    uniform = (lo & 4095) == 0xd1a
                    listed = lo >> (48 if uniform else 32) & 63
                    operands = {b: (i, clock, 'list') for b in range(6) if listed >> b & 1}
                    if lo >> 47 & 1:
                        threshold = 'UR' if uniform else str(lo >> 38 & 63)
                        operands[lo >> 44 & 7] = (i, clock, threshold)
                mask = hi >> 52 & 63
                while mask:
                    bit = mask & -mask
                    waits[bit.bit_length()-1] = i, clock, egs
                    operands.pop(bit.bit_length()-1, None)
                    mask -= bit
    output.mkdir(exist_ok=True, parents=True)
    with gzip.open(output / 'histogram.csv.gz', 'wt', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow('library producer claim gap_cap16 steps_cap16 stall producer_eg any_eg_before_wait waiter_eg count'.split())
        writer.writerows((*key, n) for key, n in sorted(counts.items()))
    with (output / 'examples.csv').open('w', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow('producer claim gap steps producer_eg cubin section producer_pc waiter_pc sb'.split())
        writer.writerows((*key, *row) for key, row in sorted(examples.items()))
    with gzip.open(output / 'depbar_operands.csv.gz', 'wt', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow('library producer claim threshold gap_cap16 steps_cap16 stall producer_eg count'.split())
        writer.writerows((*key, n) for key, n in sorted(depbars.items()))
    with (output / 'depbar_adjacent_examples.csv').open('w', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow('producer claim threshold cubin section producer_pc depbar_pc sb'.split())
        writer.writerows((*key, *row) for key, row in sorted(depbar_examples.items()))
    coverage = {}
    for lib, metric in totals:
        coverage.setdefault(lib, {})[metric] = totals[lib, metric]
    for stats in coverage.values():
        for field in ('wr', 'rd'):
            for timing in ('W1', 'W1EG'):
                stats.setdefault(f'{field}_adjacent_{timing}', 0)
    (output / 'coverage.json').write_text(json.dumps(coverage, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cubins', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    survey(args.cubins, args.output)
