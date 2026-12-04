"""First actual register read after a write claim, from nvdisasm -lrm wide -hex dumps."""
import argparse
from collections import Counter
import csv
import gzip
from multiprocessing import Pool
from pathlib import Path

from sm120_cublas_raw import ACCESS, HIGH, INST, REGISTER, ROOT
from parse_latencies import Latencies


def initialize():
    global boundaries
    boundaries = {op.encode() for op in Latencies(ROOT / 'sm120_latencies.txt').sets['cbu_pipe']}
    boundaries.add(b'DEPBAR')


def scan(path):
    lib = path.name.split('.')[0]
    hist, examples, totals = Counter(), {}, Counter()
    live = {}
    last_wait = [-1] * 6
    section = None
    fields, charts = {}, {}
    prev = -16
    pos = ends = 0
    with gzip.open(path, 'rb') as stream:
        for line in stream:
            s = line.lstrip()
            if s.startswith(b'.section\t.text.'):
                section = s.split(b'.text.', 1)[1].split(b',', 1)[0].decode()
                fields, charts = {}, {}
                totals['text_sections'] += 1
                live.clear()
                last_wait = [-1] * 6
            elif s.startswith(b'// |'):
                cols = s.split(b'|')
                if any(x.strip() in (b'GPR', b'UGPR', b'PRED', b'UPRED') for x in cols):
                    fields = {i: col.strip() for i, col in enumerate(cols)
                              if col.strip() in (b'GPR', b'UGPR', b'PRED', b'UPRED')}
                elif fields and b'#' in s:
                    charts = {i: {m.end()-1: (name, int(m[0])) for m in REGISTER.finditer(cols[i])}
                              for i, name in fields.items()}
            elif s.startswith(b'/*'):
                m = INST.match(s)
                pc, asm = int(m[1], 16), m[2]
                high = next(stream).lstrip()
                hi = int(HIGH.match(high)[1], 16)
                ui, mask, sb = hi >> 41 & 31, hi >> 52 & 63, hi >> 46 & 7
                tokens = asm.split(None, 2)
                guarded = asm.startswith(b'@')
                op = tokens[int(guarded)].split(b'.')[0]
                totals['words'] += 1
                if pc != prev + 16 or not ui:
                    live.clear()
                if pc <= prev:
                    last_wait = [-1] * 6
                prev = pc
                # PC of a prior matching req; the current instruction waits
                # before issuing, including instructions which reclaim the SB.
                accesses = []
                if live or sb < 6:
                    indicators = high.partition(b'//')[2].split(b'|')
                    for i, regs in charts.items():
                        for mark in ACCESS.finditer(indicators[i]):
                            accesses.append((regs[mark.start()], mark[0]))
                for reg, mark in accesses:
                    if mark == b'^' or reg not in live:
                        continue
                    event = live[reg]
                    if event[-1]:
                        continue
                    event[-1] = True
                    if guarded:
                        continue
                    ppc, start, start_ends, name, pui, board, pasm, _ = event
                    gap = pos - start
                    here = bool(mask & (1 << board))
                    earlier = last_wait[board] > ppc
                    key = (lib, name, min(gap, 16), pui & 15, int(pui < 16),
                           int(ends != start_ends), int(here), int(earlier))
                    hist[key] += 1
                    label = (name, gap, pc-ppc == 16)
                    if gap <= 2 and label not in examples:
                        examples[label] = (path.name, section, hex(ppc), hex(pc), pasm.decode(),
                                           asm.decode(), reg[0].decode(), reg[1], board, int(here))
                # A conditional overwrite also discards the previous writer.
                # Only unpredicated writes and first reads enter the sample.
                event = ([pc, pos, ends, op.decode(), ui, sb, asm, False]
                         if sb < 6 and not guarded and ui else None)
                for reg, mark in accesses:
                    if mark != b'v':
                        if event is None:
                            live.pop(reg, None)
                        else:
                            live[reg] = event
                while mask:
                    bit = mask & -mask
                    last_wait[bit.bit_length()-1] = pc
                    mask -= bit
                if op in boundaries or not ui:
                    live.clear()
                pos += ui & 15
                ends += 0 < ui < 16
            elif s and s.split(None, 1)[0].endswith(b':'):
                live.clear()
    return hist, examples, totals


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('dumps', type=Path)
    cli.add_argument('output', type=Path)
    cli.add_argument('-j', type=int, default=8)
    args = cli.parse_args()
    paths = sorted(args.dumps.glob('*.sm_120.cubin.gz'), key=lambda f: -f.stat().st_size)
    if not paths:
        cli.error('no disassemblies')
    hist, examples, totals = Counter(), {}, Counter()
    with Pool(args.j, initializer=initialize) as pool:
        for bins, sites, coverage in pool.imap_unordered(scan, paths):
            hist.update(bins)
            totals.update(coverage)
            for key, row in sites.items():
                if key not in examples or row < examples[key]:
                    examples[key] = row
    args.output.mkdir(exist_ok=True, parents=True)
    with gzip.open(args.output / 'first_read.csv.gz', 'wt', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow('library producer gap_cap16 stall producer_eg any_eg_before_read req_here req_earlier count'.split())
        writer.writerows((*key, n) for key, n in sorted(hist.items()))
    with (args.output / 'first_read_examples.csv').open('w', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow('producer gap adjacent cubin section producer_pc reader_pc producer_text reader_text register_file word sb req_here'.split())
        writer.writerows((*key, *row) for key, row in sorted(examples.items()))
    print(len(paths), 'cubins', dict(totals))


if __name__ == '__main__':
    main()
