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


def summarize(reports, *, relative_to=None):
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
    focus = next((name for name in ('llvm_tuned', 'tuned', 'w6') if name in names), names[-1])
    reference = relative_to or first.get('reference', 'native')
    row('kernel', 'CTA', f'{reference} µs', *names, f'{focus} P10–P90')
    row('---', *(['---:'] * (len(names) + 3)))
    totals = defaultdict(list)
    short_branches = defaultdict(lambda: defaultdict(list))
    for name, case in cases.items():
        for grid in case['timings']:
            times = defaultdict(list)
            for report in reports:
                run = report['cases'][name]['timings'][grid]['versions']
                for key in variants:
                    samples = run[key]['samples_us']
                    if len(samples) != report['pairs'] or not all(isfinite(t) and t > 0 for t in samples):
                        raise ValueError(f'{name}/{grid}/{key}: invalid samples')
                    times[key].extend(samples)
            baseline = times[key_reference]
            entries = []
            for key in names:
                ratios = sorted(t / ref for t, ref in zip(times[key], baseline, strict=True))
                value = median(ratios)
                totals[key].append(value)
                if case.get('base_stall') == 1:
                    short_branches[grid][key].append(value)
                entries.append(f'{value:.3f}')
                if key == focus:
                    k = (len(ratios)-1) // 10
                    interval = f'{ratios[k]:.3f}–{ratios[-1-k]:.3f}'
            row(name, grid, f'{median(baseline):.2f}', *entries, interval)
    row('几何均值', '', '', *(f'{geometric_mean(totals[key]):.3f}' for key in names), '')
    for grid, values in short_branches.items():
        label = f'W1 几何均值 ({len(values[focus])})'
        row(label, grid, '', *(f'{geometric_mean(values[key]):.4f}' for key in names), '')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('inputs', nargs='+', type=Path, help='JSON reports or an archive from --archive')
    parser.add_argument('--archive', type=Path, help='save all reports as one JSON.gz file')
    parser.add_argument('--relative-to', help='use this variant as the paired time denominator')
    args = parser.parse_args()
    reports = []
    for path in args.inputs:
        if path.suffix == '.gz':
            reports.extend(json.loads(gzip.decompress(path.read_bytes())))
        else:
            reports.append(json.loads(path.read_bytes()))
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
    for group in groups.values():
        summarize(group, relative_to=args.relative_to)
        print()
    if args.archive:
        if args.archive.suffix != '.gz':
            parser.error('--archive expects a .gz output file')
        packed = json.dumps(reports, separators=(',', ':')).encode()
        args.archive.write_bytes(gzip.compress(packed, mtime=0))


if __name__ == '__main__':
    main()
