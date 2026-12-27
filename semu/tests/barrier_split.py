"""Check ordering and result visibility across divergent BAR arrivals on SM120."""
import argparse
import csv
import gzip
from itertools import groupby
from pathlib import Path
from statistics import median
import tempfile

from named_barrier import DATA, ROOT, run
import probe_b2r_interlock as interlock
import probe_b2r_split_timing as timing
import probe_b2r_turnover as turnover
import probe_b2r_two_ids as two_ids
import probe_b2r_yield as handoff

GROUPS = (slice(5, 32), slice(0, 5))
HELPER = slice(32, 64)
OBSERVER = slice(64, 96)


def trials(file, fields):
    """Use each configuration once. Compare against all captured trials."""
    path = DATA / (file + '.csv')
    stream = path.open() if path.exists() else gzip.open(str(path) + '.gz', 'rt')
    with stream:
        def key(row):
            return tuple(row[f] for f in fields.split())
        for config, sample in groupby(csv.DictReader(stream), key):
            rows = list(sample)
            if {int(r['trial']) for r in rows} != set(range(20)):
                raise AssertionError(f'incomplete samples: {config}')
            yield config, rows


def check(actual, expected, *context):
    if actual != expected:
        raise AssertionError(f'{context}: {actual!r} != {expected!r}')


def simulate(cli, directory, ops, nt=64):
    (_, output), = run(cli, directory, 120, nt, ops, ('mechanism',))
    rows = dict(output)

    def read(key, lanes=HELPER):
        values = set(rows[key][lanes])
        if len(values) != 1:
            raise AssertionError((key, lanes, values))
        return values.pop()

    return read


def phase(clock, first, second):
    # Preserve the ordering of each timestamp relative to both helper
    # arrivals. Absolute hardware SR_CLOCKLO timestamps are not portable.
    return int(int(clock) >= int(first)) + int(int(clock) >= int(second))


def one_id(cli, directory, full):
    for kind, fields in [('split_timing', 'mode delay_nops'),
                         ('yield', 'mode stall variant gap delay')]:
        for config, rows in trials(kind, fields):
            if not full and int(config[-1]) != 128:
                continue
            if kind == 'yield':
                mode, stall, variant, gap, delay = config
                ops = handoff.source(mode, int(stall), variant, int(gap), int(delay))
                times = ('pre_bar', 'post_slot', 'after_result')
            else:
                ops = timing.timed_ops(config[0], int(config[1]))
                times = ('before_bar', 'after_bar', 'after_result')
            read = simulate(cli, directory, ops)
            clocks = read('helper0'), read('helper1')
            for i, r in enumerate(rows):
                g = i % 2
                lanes = GROUPS[g]
                if kind == 'yield':
                    stamps = r['helper0'], r['helper1']
                    snapshot = r[f'snapshot{g}']
                    check(read('active', lanes), int(r['active'], 16), config, g, 'MACTIVE')
                else:
                    stamps = tuple(x['before_w1_arv'] for x in rows[i-g:i-g+2])
                    snapshot = r['w1_snapshot']
                check(read('result', lanes), int(r['result']), config, g, 'result')
                check(read(f'snap{g}'), int(snapshot, 16), config, g, 'state')
                for key, column in zip(('pre', 'post', 'read'), times):
                    if r[column]:
                        check(phase(read(key, lanes), *clocks), phase(r[column], *stamps),
                              config, g, key)
            yield config


def snapshots(read, row, config):
    for key in ('b3_0', 'b4_0', 'b3_1', 'b4_1'):
        check(read(key), int(row[key], 16), config, key)
    for key in ('end3', 'end4'):
        check(read(key, slice(0, 64)), 0, config, key)


def distinct_ids(cli, directory, full):
    fields = 'form g0 g1 first_id reverse stall delay switch'
    for config, rows in trials('two_ids', fields):
        form, m0, m1, first, reverse, stall, delay, switch = config
        if not full and (delay != '128' or first != '3' or stall != '1'):
            continue
        ops = two_ids.source(form, m0, m1, int(first), reverse == 'True',
                             int(stall), int(delay), switch)
        read = simulate(cli, directory, ops)
        for r in rows:
            snapshots(read, r, config)

            def marker(key, lanes, column):
                if r[column]:
                    check(phase(read(key, lanes), read('h0'), read('h1')),
                          phase(r[column], r['helper0'], r['helper1']), config, column)

            for key in ('pre', 'last', 'next'):
                marker(key, GROUPS[1], f'g1_{key}')
            for i, lanes in enumerate(GROUPS):
                for key in ('post', 'read'):
                    marker(key, lanes, f'{key}{i}')
                check(read('result', lanes), int(r[f'result{i}']), config, i, 'result')
                check(read('active', lanes), int(r[f'active{i}'], 16), config, i, 'MACTIVE')
        yield config


def instructions(cli, directory, full):
    tests = {test[0]: test for test in interlock.TESTS}
    for config, rows in trials('interlock', 'op pending delay stall'):
        name, pending, delay, stall = config
        if not full and (delay != '128' or stall != '8'):
            continue
        ops = interlock.source(tests[name], int(pending), int(delay), int(stall))
        read = simulate(cli, directory, ops)
        for r in rows:
            snapshots(read, r, config)
            for key in ('pre', 'post', 'used'):
                check(phase(read(key, GROUPS[1]), read('h0'), read('h1')),
                      phase(r[key], r['helper0'], r['helper1']), config, key)
            # The LDC reads the device pointer itself. The native VA differs.
            value = read('value', slice(0, 1))
            if name not in ('LDC', 'CS2R', 'S2R.clock'):
                check(value, int(r['lane0'], 16), config, 'value')
            if pending == '1' and name in ('BAR.ARV', 'BAR.off', 'NOP', 'S2R.clock', 'B2R.live'):
                check(read('post', GROUPS[1]) - read('h0'), int(r['post']) - int(r['helper0']),
                      config, 'issue spacing')
                if name == 'S2R.clock':
                    check(value - read('h0'), int(r['x_clock']) - int(r['helper0']), config, 'clock')
        yield config


def reset(cli, directory, full):
    fields = 'serial helper_delay gap spacing g1_result'
    for config, rows in trials('turnover', fields):
        serial, delay, gap, spacing, previous = config
        if not full and delay != '128':
            continue
        ops = turnover.source(int(delay), int(gap), int(spacing), int(serial), bool(previous))
        read = simulate(cli, directory, ops, 96)
        check(read('end', slice(0, 96)), 0, config, 'end')
        for r in rows[::turnover.N]:
            for key, col in [('immediate', 'w1_after_first'), ('before1', 'w1_before_second'),
                             ('res0', 'w1_result0'), ('res1', 'w1_result1')]:
                check(read(key), int(r[col], 10 if key.startswith('res') else 16), config, key)
            for i, lanes in enumerate(GROUPS):
                check(read('result', lanes), int(r[f'result{i}']), config, i)
            if previous:
                for key in ('result', 'warp', 'bar'):
                    check(read('prev_' + key, GROUPS[1]), int(r['g1_' + key]), config, key)
        # The observer can miss the short zero window. Its samples must
        # progress through the same states in order, with no stale rollback.
        words = [read(f'b{i}', OBSERVER) for i in range(turnover.N)]
        clocks = [read(f't{i}', OBSERVER) for i in range(turnover.N)]
        measured = [int(b['w2_clock']) - int(a['w2_clock'])
                    for a, b in zip(rows, rows[1:]) if b['sample'] != '0']
        check(median(b - a for a, b in zip(clocks, clocks[1:])), median(measured),
              config, 'median sample interval')
        sequence = [k for k, _ in groupby(words)]
        if sequence not in ([0x80201b01, 0, 0x80200501], [0x80201b01, 0x80200501]):
            raise AssertionError((config, [hex(s) for s in sequence]))
        yield config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, default=ROOT / 'semu/build/cli/semu')
    parser.add_argument('--full', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for group in (one_id, distinct_ids, instructions, reset):
            count = len(list(group(args.cli, Path(tmp), args.full)))
            print(f'{group.__name__}: {count} CPU replays matched', flush=True)


if __name__ == '__main__':
    main()
