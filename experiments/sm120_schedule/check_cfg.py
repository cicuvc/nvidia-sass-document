"""Differential sm120 CFG, register and memory checks for grouped and tuned schedules."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/asm_construct'))
import probe_schedule_fuzz as probe
from assembler import import_sass
from assembler.sass_schedule import _bracket
from experiments.sm120_schedule.benchmark import CONTROL_MASK, VARIANTS


REGS = 16
TAILS = ('imad-imad', 'iadd3-iadd3', 'ffma-ffma', 'iadd-fadd')


def make_case(seed, length, tensor_rate):
    """Cycle through the stock CFG shapes and add fixed-trip UPq loop gates."""
    round_no = seed // len(probe.flow.SHAPES)
    gate = round_no % 3
    case = probe.generate(seed, REGS, length, .35, .25, .80, tail=TAILS[round_no % len(TAILS)],
                          memory=True, tensor_rate=tensor_rate, cfg='mixed', cfg_uniform_loop=bool(gate))
    if not gate or case.cfg.shape != 'loop':
        return case
    # No lane split inside this fixed-trip loop. UR12 and UP2 are outside
    # the generator's register pool. Use both UPq polarities on the latch.
    branch, = [line for line in case.body if line.startswith('@P5 BRA.U.ANY ')]
    idx = case.body.index(branch)
    target = branch.split(' ', 2)[-1]
    cmp, pred = ('LT', 'UP2') if gate == 1 else ('GE', '!UP2')
    latch = [
        'UIADD3 UR12,UPT,UPT,UR12,1,URZ;',
        f'UISETP.{cmp}.U32.AND UP2,UPT,UR12,{case.cfg.trips},UPT;',
        f'BRA.U {pred},{target}',
    ]
    return replace(case, init=[*case.init, 'UMOV UR12,0;'],
                   body=case.body[:idx] + latch + case.body[idx+1:])


def build(cases, stats):
    lines, spans = probe.layout(cases, REGS)
    ref, baseline = probe.reference(lines, memory=True)
    candidates = {name: ref.copy() for name in ('grouped', 'tuned', 'retimed')}
    for case, (a, b) in zip(cases, spans, strict=True):
        stats[case.cfg.shape] += 1
        stats['UPq'] += any(line.startswith('BRA.U ') for line in case.body)
        body = import_sass('\n'.join(lines[a:b]))
        stats['instructions'] += len(body.instructions)
        tuned = body.schedule(**VARIANTS['tuned'])
        profile = VARIANTS['tuned']['latency_profile']
        stats.update(probe.flow.scoreboard_counts(tuned, case.cfg))
        versions = (
            ('grouped', body.schedule(**VARIANTS['grouped']), None),
            ('tuned', tuned, profile),
            ('retimed', tuned.randomize_schedule(seed=case.seed, latency_profile=profile), profile),
        )
        for name, trial, profile in versions:
            trial.verify_schedule(latency_profile=profile)
            candidate = candidates[name]
            for pc, inst in enumerate(trial.instructions, a):
                candidate[pc] = lines[pc] + _bracket(inst.complete_controls())
            candidate[b:b+2] = probe.BODY_DRAINS
    images = {'reference': baseline}
    for name, candidate in candidates.items():
        image = probe.compile_image(candidate, memory=True)
        for pc, ((lo, hi), (lo0, hi0)) in enumerate(zip(image.encoded, baseline.encoded, strict=True)):
            if lo != lo0 or (hi ^ hi0) & ~CONTROL_MASK:
                raise ValueError(f'{name} changed a non-control bit at i{pc}')
        images[name] = image
    return images


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--cases', type=int, default=24)
    parser.add_argument('--batch-size', type=int, default=8)
    parser.add_argument('--length', type=int, default=64)
    parser.add_argument('--tensor-rate', type=float, default=0)
    parser.add_argument('--reps', type=int, default=3)
    parser.add_argument('--cpu-only', action='store_true')
    args = parser.parse_args()
    if min(args.cases, args.batch_size, args.reps) < 1 or args.length < 2 or not 0 <= args.tensor_rate <= 1:
        parser.error('positive counts, length >= 2 and tensor rate in [0, 1] required')
    if min(args.cases, args.batch_size) * len(probe.outputs(REGS, True, True)) * probe.ROW > 1 << 23:
        parser.error('snapshot offsets exceed the memory displacement limit')
    stats = Counter()
    stop = args.seed + args.cases
    for first in range(args.seed, stop, args.batch_size):
        seeds = range(first, min(first + args.batch_size, stop))
        print(f'seeds {first}..{seeds[-1]}', flush=True)
        cases = [make_case(seed, args.length, args.tensor_rate) for seed in seeds]
        images = build(cases, stats)
        if args.cpu_only:
            continue
        inputs = b''.join(c.inputs for c in cases)
        diff = probe.compare_cfg(images, cases, REGS, args.reps, inputs, {}, timeout=60)
        if diff:
            raise AssertionError(f'first difference: {diff}')
        stats['launches'] += 2 + (len(images)-1) * args.reps
    print(f'{args.cases} cases passed', dict(sorted(stats.items())))


if __name__ == '__main__':
    main()
