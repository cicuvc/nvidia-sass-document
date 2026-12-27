"""CPU replay of the CTA named barrier probes and their hardware captures."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/asm_construct")]
import probe_b2r as probe  # noqa: E402
import probe_b2r_retention as retention  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, execute_image  # noqa: E402

DATA = ROOT / "notes/sm120/data/b2r"
H100 = Path(__file__).with_name("data") / "b2r_h100.jsonl.gz"
MODES = ("precise", "fast", "mechanism")


def prepare(arch, nt, ops, initial=None):
    reads = [op for op in ops if isinstance(op, tuple)]
    size = nt * len(reads) * 4
    arena = Arena()
    ptr = arena.buffer(b'\xcd' * size if initial is None else initial)
    params = struct.pack('<Q', ptr.offset)
    desc = Launch(arch, '_Z5probe', (1, 1, 1), (nt, 1, 1), (1, 1, 1), 0,
                  params.hex(), arena.segments, len(arena.before))
    return probe.kernel(ops, nt, f'sm{arch}'), desc, arena, reads


def run(cli, directory, arch, nt, ops, modes, initial=None, *, full=False):
    code, desc, arena, reads = prepare(arch, nt, ops, initial)
    cubin = directory / 'probe.cubin'
    cubin.write_bytes(code)
    offset, capacity = arena.segments[0]
    end = offset + capacity
    for mode in modes:
        policies = ('report', 'trap', 'stale') if full else ('trap',)
        for hazard in policies if mode == 'mechanism' else (None,):
            extra = [f'--hazards={hazard}'] if hazard else []
            label = f'{mode}/{hazard}' if hazard else mode
            with execute_image(cli, desc, cubin, arena.before, mode, extra, 15) as (buf, _):
                if buf[:offset] != arena.before[:offset] or buf[end:] != arena.before[end:]:
                    raise AssertionError(f'{label}: output guard changed')
                rows = [(key, struct.unpack_from(f'<{nt}I', buf, offset + i * nt * 4))
                        for i, (key, _, _) in enumerate(reads)]
                yield label, rows


def captures(path, repeats):
    """Retain read order, including duplicate read names in the reuse probe."""
    by_case = {}
    with gzip.open(path, 'rt') as stream:
        for line in stream:
            row = json.loads(line)
            trials = by_case.setdefault(row['case'], {})
            trials.setdefault(row['trial'], []).append((row['read'], tuple(row['lanes'])))
    for key, trials in by_case.items():
        if set(trials) != set(range(repeats)) or any(t != trials[0] for t in trials.values()):
            raise AssertionError(f'{path} {key}: missing trials or unstable reference')
    return {key: trials[0] for key, trials in by_case.items()}


def retained():
    # The CSV records lane zero of each warp after the probe verified all lanes.
    cases = {}
    with gzip.open(DATA / 'retention.csv.gz', 'rt') as stream:
        for row in csv.DictReader(stream):
            inputs = tuple(int(row[k]) for k in ('id_a', 'id_b', 'x', 'y', 'z'))
            case = (*inputs, row['variant'])
            values = tuple(int(row[f'w{tid // 32}']) for tid in range(128))
            cases.setdefault(case, {}).setdefault(int(row['trial']), []).append((row['read'], values))
    if len(cases) != 12:
        raise AssertionError('incomplete retention series')
    for case, trials in cases.items():
        if set(trials) != set(range(20)) or any(t != trials[0] for t in trials.values()):
            raise AssertionError(f'{case}: missing trials or unstable reference')
        yield case, trials[0]


def h100_samples(directory):
    """Seven converged controls, one CTA each. Called only by h100_smoke.py."""
    refs = captures(H100, 1)
    for name, nt, ops in probe.cases():
        if name not in refs:
            continue
        code, desc, arena, _ = prepare(90, nt, ops)
        offset = arena.segments[0][0]
        for i, (_, words) in enumerate(refs[name]):
            struct.pack_into(f'<{nt}I', arena.expected, offset + i * nt * 4, *words)
        case = directory / name
        desc.save(case, code, arena)
        yield case, (code, desc.kernel, desc.grid, desc.block, 0,
                     [(True, bytes.fromhex(desc.params))], bytes(arena.before))


def compare(name, rows, expected):
    for (key, actual), (label, wanted) in zip(rows, expected, strict=True):
        if key != label:
            raise AssertionError(f'{name}: read {key!r} != {label!r}')
        for tid, (x, y) in enumerate(zip(actual, wanted, strict=True)):
            if x != y:
                raise AssertionError(f'{name} {key} tid={tid}: {x:#010x} != {y:#010x}')


def state_cases(all_targets=False):
    full = captures(DATA / 'rtx5090.jsonl.gz', 20)
    if full != captures(ROOT / 'notes/sm80/data/b2r/a100.jsonl.gz', 5):
        raise AssertionError('converged A100 and RTX 5090 controls disagree')
    partial = captures(DATA / 'split.jsonl.gz', 20)
    returns = captures(DATA / 'returns.jsonl.gz', 1)
    hopper = captures(H100, 1)
    if (len(full), len(partial), len(returns), len(hopper)) != (45, 32, 2, 7):
        raise AssertionError('incomplete B2R capture')
    for name, nt, ops in probe.cases():
        reference = full.pop(name)
        yield 120, name, nt, ops, reference, None
        native = name in hopper
        if native:
            compare(name, reference, hopper.pop(name))
        if native or all_targets:
            for arch in (90, 100):
                yield arch, name, nt, ops, reference, None
    for name, nt, ops in probe.split_cases():
        yield 120, name, nt, ops, partial.pop(name), None
    for name, nt, ops in probe.return_cases():
        yield 120, name, nt, ops, returns.pop(name), None
    if full or partial or hopper or returns:
        raise AssertionError('unreplayed capture')
    for case, expected in retained():
        initial = b'\xcd' * retention.FLAG_BASE + bytes(5 * 512)
        yield 120, str(case), 128, retention.source(*case), expected, initial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, default=ROOT / 'semu/build/cli/semu')
    parser.add_argument('--mode', choices=MODES, action='append')
    parser.add_argument('--full', action='store_true',
                        help='all converged controls on three targets and every mechanism policy')
    args = parser.parse_args()
    launches = words = 0
    with tempfile.TemporaryDirectory() as tmp:
        for arch, name, nt, ops, expected, initial in state_cases(args.full):
            try:
                for mode, rows in run(args.cli, Path(tmp), arch, nt, ops, args.mode or MODES,
                                      initial, full=args.full):
                    compare(f'sm{arch} {mode} {name}', rows, expected)
                    launches += 1
                    words += len(rows) * nt
            except RuntimeError as error:
                raise RuntimeError(f'sm{arch} {name}: {error}') from error
    print(f'CTA barrier state: {launches} CPU replays, {words} words matched')


if __name__ == '__main__':
    main()
