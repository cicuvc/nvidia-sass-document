"""Replay RTX 5090 BAR issue experiments on the CPU, without CUDA or NCU."""
import argparse
import csv
from pathlib import Path
import struct
import tempfile

from named_barrier import DATA, ROOT
import probe_sm120_bar_classes as classes
import probe_sm120_barwait as controls
from assembler import assemble
from semu.tools.triton_replay import Arena, Launch, execute_image


def records(path):
    with path.open() as source:
        yield from csv.DictReader(source)


def window(cli, directory, text, kernel='bar_pc'):
    arena = Arena()
    ptr = arena.buffer(b'\xcd' * (16 * 64))
    desc = Launch(120, f'_Z{len(kernel)}{kernel}', (1, 1, 1), (64, 1, 1),
                  (1, 1, 1), 0, struct.pack('<Q', ptr.offset).hex(),
                  arena.segments, len(arena.before))
    cubin = directory / 'window.cubin'
    cubin.write_bytes(assemble(text, strict_deps=True))
    with execute_image(cli, desc, cubin, arena.before, 'mechanism',
                       ['--issue-trace', '--hazards=trap'], 10) as (buf, report):
        data = list(struct.iter_unpack('<4I', buf[ptr.offset:ptr.offset + 1024]))
    # The first CTA rendezvous is near simultaneous.
    # The long wait belongs to W0's test window, whose helper delays ~960 clocks.
    issues = report['mechanism']['issues']
    if sum(e['barrier_wait'] for e in issues) != report['mechanism']['barrier_wait_cycles']:
        raise AssertionError('barrier time accounting')
    waits = [e['pc'] for e in issues if e['warp'] == 0 and e['barrier_wait'] > 100]
    return data, waits, report['races']


def positions(cli, directory, full):
    """Compare the sampled wait PC as well as clocks before and after X."""
    path = DATA.parent / 'bar_defer_5090'
    ops = {key: f'{op};[{wr}:{rd}:{{}}:8:0]' for key, op, wr, rd in classes.ops()}
    observed = {r['name']: r for r in records(path / 'classes.csv')}
    short = {'mov', 'cs2r', 'elect', 'uiadd3_copy', 'umov_copy', 'nop_off',
             'ulepc', 'voteu', 'depbar', 's2r', 'dfma', 'lds_off', 'hmma'}
    for row in records(path / 'clocks.csv'):
        name = row['name']
        if not full and name not in short:
            continue
        defer = int(row['defer'])
        source = classes.pc_source(ops[name], defer, timed=True)
        lanes, waits, _ = window(cli, directory, source)
        helper = lanes[32][0]
        timing = tuple(row[f'early_{k}'] == row['samples'] for k in ('before', 'after'))
        sample = observed[name]
        # The timed build has one extra clock before BAR. The NCU table
        # uses the untimed X PC. PC offsets here are relative to that X.
        prefix = 'defer' if defer else 'sync'
        fields = ('bar', 'first_clock', 'x', 'second_clock', 'nop')
        peak = max(range(len(fields)), key=lambda i: int(sample[f'{prefix}_{fields[i]}']))
        expected = int(sample['pc'], 16) + 16 * (peak - 1)
        if waits != [expected] or any((a < helper, b < helper) != timing
                                      for _, a, b, _ in lanes[:32]):
            raise AssertionError((name, defer, waits, expected, lanes[0], helper, timing))
        yield name
    for r in records(path / 'direct_umov.csv'):
        source = classes.pc_source('UMOV UR14, UR9;[7:7:{}:8:0]', 1, int(r['stall']),
                                   int(r['eg']), timed=True, direct=True)
        lanes, _, _ = window(cli, directory, source)
        helper = lanes[32][0]
        expected = tuple(r[f'early_{k}'] == r['samples'] for k in ('first', 'second'))
        if any((a < helper, b < helper) != expected for _, a, b, _ in lanes[:32]):
            raise AssertionError((r, lanes[0], helper))
        yield 'direct'
    if full:
        for r in records(path / 'boundary.csv'):
            source = classes.pc_source(ops[r['name']], int(r['defer']), int(r['stall']),
                                       int(r['eg']), timed=True)
            _, waits, _ = window(cli, directory, source)
            fields = ('bar', 'first_clock', 'x', 'second_clock', 'nop')
            peak = max(range(len(fields)), key=lambda i: int(r['barrier_' + fields[i]]))
            expected = int(observed[r['name']]['pc'], 16) + 16 * (peak - 1)
            if waits != [expected]:
                raise AssertionError((r, waits))
            yield 'boundary'


def control(word):
    return int(word[1:].removesuffix('EG')), int(word.endswith('EG'))


def intervals(cli, directory, full):
    for row in records(DATA.parent / 'barwait_controls_5090.csv'):
        if not full and (row['op'], row['bar'], row['middle'], row['op_ctl']) not in {
                ('LDS', 'W2', 'W3', 'W8'), ('LDS', 'W2', 'W3EG', 'W8'),
                ('LDS', 'W1EG', 'W1EG+W1', 'W8'), ('LDS', 'W5EG', '-', 'W8'),
                ('UMOV', 'W5', '-', 'W8'), ('CLOCK', 'W6', '-', '-')}:
            continue
        bar, eg = control(row['bar'])
        middle = tuple(control(w) for w in row['middle'].split('+') if w != '-')
        gap, op_eg = control(row['op_ctl']) if row['op_ctl'] != '-' else (8, 0)
        text = controls.source(row['op'], bar, int(row['defer']), eg, gap, op_eg, middle)
        data, _, races = window(cli, directory, text, 'bar')
        # An early LDS precedes the peer STS and the acquire. Check all
        # readers race and that a correctly delayed load has no reports.
        expected_races = 32 if row['old'] == row['samples'] else 0
        if len(races) != expected_races or any({r['a_insn'], r['b_insn']} != {'LDS', 'STS'}
                                                for r in races):
            raise AssertionError((row, len(races), races[:1]))
        for _, value, after, _ in data[:32]:
            if ((after < data[32][0]) != (row['early'] == row['samples']) or
                    row['op'] == 'LDS' and value != int(row['old'] == '0')):
                raise AssertionError((row, value, after, data[32][0]))
        yield row['op']
    for row in records(DATA.parent / 'barwait_chains_5090.csv'):
        n = int(row['adds'])
        if not full and n != 64:
            continue
        eg = int(row['eg'])
        text = controls.source(row['tail'], 10, int(row['defer']), eg, 8, eg, chain=n)
        data, _, _ = window(cli, directory, text, 'bar')
        if (any(value != n for _, value, _, _ in data) or
                any((after < data[32][0]) != (row['early'] == row['samples'])
                    for _, _, after, _ in data[:32])):
            raise AssertionError((row, data[0], data[32]))
        yield 'chain'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, default=ROOT / 'semu/build/cli/semu')
    parser.add_argument('--full', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for group in (positions, intervals):
            count = len(list(group(args.cli, Path(tmp), args.full)))
            print(f'{group.__name__}: {count} CPU replays matched', flush=True)


if __name__ == '__main__':
    main()
