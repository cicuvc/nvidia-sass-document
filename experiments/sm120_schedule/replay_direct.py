"""Rebuild measured direct LLVM cubins without a GPU or CUDA tools and check their hashes."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from assembler import assemble_kernel
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.pipeline import SCOREBOARD_POLICIES
from experiments.sm120_schedule import (
    atomics, collectives, compare_llvm, flow, fp64, packed, refine, rows, staged, tensor, tiles,
)

SOURCES = {module.__name__.rsplit('.', 1)[1]: module.source for module in (
    atomics, collectives, flow, fp64, packed, refine, rows, staged, tensor, tiles,
)}
SOURCES['direct'] = compare_llvm.source
VERSIONS = ('llvm_default', 'llvm_tuned')


def references():
    """Use only hashes in the archives. IR comes from the checked-out examples."""
    cases = {}
    for path, expected in [('snapshot-13.4.json.gz', 37), ('fp64-9853f934-13.4.json.gz', 5)]:
        count = len(cases)
        with gzip.open(HERE / path) as fp:
            reports = json.load(fp)
        for report in reports:
            suite = report.get('suite', 'direct')
            for name, case in report['cases'].items():
                if 'direct' not in case:
                    continue
                digests = {v: case['direct'][v]['sha256'] for v in VERSIONS}
                data = (suite, case['ir_sha256'], digests)
                if cases.setdefault(name, data) != data:
                    raise ValueError(f'{name}: archives disagree on the original IR or cubin')
        if len(cases) - count != expected:
            raise ValueError(f'{path}: expected {expected} direct kernels')
    return cases


def check_scoreboards(text, images):
    """Apply, replay and undo each alternative to both automatic schedules."""
    kernel = select_ir(text)
    changed = total = 0

    def request(session, message):
        result = session.dispatch(message)
        if not result['ok']:
            raise ValueError(f'{kernel.name}: {result.get("error", result)}')
        return result

    for version in VERSIONS:
        options = dict(order_strategy='default', schedule_mode=version.removeprefix('llvm_'))
        session = Session(kernel, **options)
        original = session.revision
        default = session.compiled.machine.cfg_scoreboards
        if session.compiled.cubin != images[version]:
            raise ValueError(f'{kernel.name}/{version}: session and compiler images differ')
        edits = [[dict(op='scoreboards', policy=p)] for p in SCOREBOARD_POLICIES if p != default]
        batch = request(session, dict(op='preview', base=original, candidates=edits, compact=True))
        for trial, edit in zip(batch['candidates'], edits, strict=True):
            label = f"{kernel.name}/{version}/{edit[0]['policy']}"
            if not trial['ok']:
                raise ValueError(f"{label}: {trial['error']}")
            request(session, dict(op='apply', base=original, edits=edit,
                                  expected_revision=trial['revision']))
            compiled = session.compiled
            if compiled.machine.cfg_scoreboards != edit[0]['policy']:
                raise ValueError(f'{label}: scheduling policy mismatch')
            rebuilt = assemble_kernel(compiled.sass, arch='sm120', strict_deps=True)
            if rebuilt.code != compiled.cubin:
                raise ValueError(f'{label}: strict assembly mismatch')
            patch = request(session, dict(op='patch', checked=True))['patch']
            fresh = Session(kernel, **options)
            request(fresh, json.loads(json.dumps(patch)))
            if fresh.compiled.cubin != compiled.cubin or fresh.revision != session.revision:
                raise ValueError(f'{label}: checked patch mismatch')
            changed += compiled.cubin != images[version]
            total += 1
            request(session, dict(op='apply', base=session.revision, expected_revision=original,
                                  edits=[dict(op='scoreboards', policy=default)]))
            if session.compiled.cubin != images[version]:
                raise ValueError(f'{label}: baseline not restored')
    return total, changed


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('names', nargs='*', help='kernel names, by default all archived direct kernels')
    parser.add_argument('--dump-dir', type=Path,
                        help='also save LLVM IR, SASS and cubins and check strict reassembly')
    parser.add_argument('--check-scoreboards', action='store_true',
                        help='also preview, replay and restore each alternative scoreboard policy')
    args = parser.parse_args()
    refs = references()
    names = sorted(set(args.names) or refs.keys())
    unknown = set(names) - refs.keys()
    if unknown:
        parser.error(f'unknown kernels {sorted(unknown)}, choose from {", ".join(sorted(refs))}')
    if args.dump_dir:
        args.dump_dir.mkdir(parents=True, exist_ok=True)
    matches = edits = changed = 0
    for name in names:
        suite, ir_digest, expected = refs[name]
        text = SOURCES[suite](name)
        if sha256(text.encode()).hexdigest() != ir_digest:
            print(f'{name}: LLVM IR changed, remeasure before using the archived times')
            continue
        images = compare_llvm.direct_images(name, text, {}, args.dump_dir)
        if args.check_scoreboards:
            n, k = check_scoreboards(text, images)
            edits += n
            changed += k
        for version in VERSIONS:
            if args.dump_dir:
                mode = version.removeprefix('llvm_')
                source = args.dump_dir / f'{name}.{mode}.sass'
                rebuilt = assemble_kernel(source.read_text(), arch='sm120', strict_deps=True)
                if rebuilt.code != images[version]:
                    raise ValueError(f'{source} did not reassemble to the direct cubin')
                (args.dump_dir / f'{name}.{mode}.cubin').write_bytes(images[version])
            digest = sha256(images[version]).hexdigest()
            if digest == expected[version]:
                matches += 1
            else:
                print(f'{name}/{version}: expected {expected[version]}, generated {digest}')
    total = len(VERSIONS) * len(names)
    print(f'{matches}/{total} direct cubin hashes matched across {len(names)} LLVM inputs')
    if args.check_scoreboards:
        print(f'{edits} scoreboard edits verified and restored, {changed} produced a distinct image')
    return int(matches != total)


if __name__ == '__main__':
    sys.exit(main())
