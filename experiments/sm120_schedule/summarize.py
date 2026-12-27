"""Pool paired measurements of identical cubins and print a Markdown comparison."""

from argparse import ArgumentParser
from collections import defaultdict
import gzip
import json
from math import isfinite
from pathlib import Path
from statistics import geometric_mean, median


def signature(report):
    """Require equal images, device, launch options and shape sets across seeds."""
    fixed = {k: v for k, v in report.items() if k not in ('seed', 'cases')}
    cases = {}
    for name, case in report['cases'].items():
        if not case.get('timings'):
            raise ValueError(f'{name}: timing samples missing')
        shapes = {}
        for grid, run in case['timings'].items():
            shapes[grid] = dict(run, versions=sorted(run['versions']))
        cases[name] = dict(case, timings=shapes)
    return fixed, cases


def row(*cells):
    print('| ' + ' | '.join(map(str, cells)) + ' |')


def summarize(reports, *, relative_to=None, focus=None, emit=row):
    """Return the median paired ratio for each kernel, shape and candidate."""
    first = reports[0]
    if any(signature(r) != signature(first) for r in reports[1:]):
        raise ValueError('incompatible reports, check device, cubin hashes, cases and options')
    seeds = {r['seed'] for r in reports}
    if len(seeds) != len(reports):
        raise ValueError('repeated seed')
    cases = first['cases']
    one_case = next(iter(cases.values()))
    variants = next(iter(one_case['timings'].values()))['versions']
    key_reference = relative_to or 'native'
    if key_reference not in variants:
        raise ValueError(f'{key_reference}: expected one of {", ".join(variants)}')
    names = [name for name in variants if name != key_reference]
    if not names:
        raise ValueError('no timed candidates')
    if focus is None:
        focus = next((name for name in ('llvm_tuned', 'tuned', 'w6') if name in names), names[-1])
    elif focus not in names:
        raise ValueError(f'{focus}: expected a candidate other than {key_reference}')
    reference = relative_to or first.get('reference', 'native')
    emit('kernel', 'CTA', f'{reference} µs', *names, f'{focus} P10–P90')
    emit('---', *(['---:'] * (len(names) + 3)))
    totals = defaultdict(list)
    short_branches = defaultdict(lambda: defaultdict(list))
    medians = {}
    for name, case in cases.items():
        for grid in case['timings']:
            times = defaultdict(list)
            for report in reports:
                run = report['cases'][name]['timings'][grid]['versions']
                if run.keys() != variants.keys():
                    raise ValueError(f'{name}/{grid}: inconsistent variants across shapes')
                for key in variants:
                    samples = run[key]['samples_us']
                    if not samples or len(samples) != report['pairs'] or not all(isfinite(t) and t > 0 for t in samples):
                        raise ValueError(f'{name}/{grid}/{key}: invalid samples')
                    times[key].extend(samples)
            baseline = times[key_reference]
            medians[name, grid] = {}
            entries = []
            for key in names:
                ratios = sorted(t / ref for t, ref in zip(times[key], baseline, strict=True))
                value = median(ratios)
                medians[name, grid][key] = value
                totals[key].append(value)
                if case.get('base_stall') == 1:
                    short_branches[grid][key].append(value)
                entries.append(f'{value:.3f}')
                if key == focus:
                    k = (len(ratios)-1) // 10
                    interval = f'{ratios[k]:.3f}–{ratios[-1-k]:.3f}'
            emit(name, grid, f'{median(baseline):.2f}', *entries, interval)
    emit('几何均值', '', '', *(f'{geometric_mean(totals[key]):.3f}' for key in names), '')
    for grid, values in short_branches.items():
        label = f'W1 几何均值 ({len(values[focus])})'
        emit(label, grid, '', *(f'{geometric_mean(values[key]):.4f}' for key in names), '')
    return medians


def overview(groups, *, ratios=()):
    """Combine matched suites, giving every kernel/grid shape equal weight.

    Controls-only and direct LLVM comparisons have different coverage.
    Keep per-column counts and reject snapshots with mixed runtime settings.
    """
    requested = {}
    for label in ratios:
        names = label.split('/')
        if len(names) != 2 or not all(names) or names[0] == names[1]:
            raise ValueError(f'{label}: expected a pair of distinct candidates as numerator/denominator')
        requested[label] = names
    rows = {}
    driver = settings = None
    for (suite, *_), reports in groups.items():
        head = reports[0]
        if suite in rows or head.get('reference', 'native') != 'native':
            raise ValueError('overview expects one native comparison per suite')
        compiler = head.get('driver_sha256')
        if compiler:
            if driver and driver != compiler:
                raise ValueError('overview requires one LLVM driver')
            driver = compiler
        shared = {key: head.get(key) for key in (
            'device', 'nvcc', 'driver_api', 'latency_sha256', 'pairs', 'batch', 'launch_flags')}
        shared['seeds'] = sorted(r['seed'] for r in reports)
        if settings and settings != shared:
            raise ValueError('overview requires matching devices, policies, seeds and timing options')
        settings = shared
        native = summarize(reports, emit=lambda *cells: None)
        if not requested:
            rows[suite] = native
            continue
        # Preserve coverage even when a suite has no measurements of one
        # comparison. Dividing two medians would destroy within-round pairing.
        rows[suite] = {shape: {} for shape in native}
        variants = set(next(iter(native.values()))) | {'native'}
        by_base = {'native': native}
        for label, (candidate, base) in requested.items():
            if candidate not in variants or base not in variants:
                continue
            if base not in by_base:
                by_base[base] = summarize(reports, relative_to=base, emit=lambda *cells: None)
            for shape, values in by_base[base].items():
                rows[suite][shape][label] = values[candidate]

    keys = sorted({key for data in rows.values() for points in data.values() for key in points})
    missing = requested.keys() - set(keys)
    if missing:
        raise ValueError(f'no paired samples for {", ".join(sorted(missing))}')
    row('suite', 'kernels', 'shapes', *keys)
    row('---', *['---:'] * (len(keys) + 2))
    totals = defaultdict(list)
    for suite, data in sorted(rows.items()):
        cells = []
        for key in keys:
            values = [points[key] for points in data.values() if key in points]
            cells.append(f'{geometric_mean(values):.3f}' if values else '—')
            totals[key].extend((points[key], suite, name, grid)
                               for (name, grid), points in data.items() if key in points)
        row(suite, len({name for name, _ in data}), len(data), *cells)
    print()
    row('version', 'kernels', 'shapes', 'geomean', 'P10', 'P90', 'max', 'kernel', 'CTA')
    row('---', '---:', '---:', '---:', '---:', '---:', '---:', '---', '---:')
    for key in keys:
        records = sorted(totals[key])
        high, _, worst, grid = records[-1]
        count = len({(suite, name) for _, suite, name, _ in records})
        values = [value for value, *_ in records]
        k = (len(values) - 1) // 10
        row(key, count, len(values), f'{geometric_mean(values):.3f}', f'{values[k]:.3f}',
            f'{values[-1-k]:.3f}', f'{high:.3f}', worst, grid)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('inputs', nargs='+', type=Path, help='JSON reports or an archive from --archive')
    parser.add_argument('--archive', type=Path, help='save all reports as one JSON.gz file')
    parser.add_argument('--relative-to', help='use this variant as the paired time denominator')
    parser.add_argument('--focus', help='show the P10–P90 interval for this candidate')
    parser.add_argument('--overview', action='store_true',
                        help='combine suites from a single matched experiment')
    parser.add_argument('--ratio', dest='ratios', action='append', default=[], metavar='A/B',
                        help='show paired A/B in the overview where both exist (repeatable)')
    args = parser.parse_args()
    reports = []
    for path in args.inputs:
        if path.suffix == '.gz':
            items = json.loads(gzip.decompress(path.read_bytes()))
        else:
            items = [json.loads(path.read_bytes())]
        if (not isinstance(items, list) or not items
                or any(not isinstance(r, dict) or not isinstance(r.get('cases'), dict)
                       or not r['cases'] or not all(isinstance(c, dict) and c.get('timings')
                                                   for c in r['cases'].values()) for r in items)):
            parser.error(f'{path} does not contain paired timing reports')
        reports.extend(items)
    groups = defaultdict(list)
    for report in reports:
        direct = 'direct' in next(iter(report['cases'].values()))
        suite = report.get('suite', 'direct' if direct else 'controls')
        profiles = tuple(sorted(report.get('latency_sha256', {}).items()))
        # Earlier backedge probes recorded the matrix through their case
        # names. Keep the independent chains and short-loop runs separate.
        matrix = tuple(sorted(report['cases'])) if suite == 'backedge' else None
        layout = report.get('counter_layout')
        replicas = tuple(sorted(report.get('replicas', {}).items()))
        groups[suite, report.get('padding_policy'), profiles, matrix, layout, replicas].append(report)
    if args.overview:
        if args.relative_to or args.focus:
            parser.error('use --ratio A/B to select paired comparisons with --overview')
        overview(groups, ratios=args.ratios)
    else:
        if args.ratios:
            parser.error('--ratio requires --overview')
        for group in groups.values():
            summarize(group, relative_to=args.relative_to, focus=args.focus)
            print()
    if args.archive:
        if args.archive.suffix != '.gz':
            parser.error('--archive expects a .gz output file')
        packed = json.dumps(reports, separators=(',', ':')).encode()
        args.archive.write_bytes(gzip.compress(packed, mtime=0))


if __name__ == '__main__':
    main()
