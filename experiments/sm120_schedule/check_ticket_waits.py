"""Compare extra waits between same-address ATOMG instructions at six contention levels."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import shutil
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_kernel
from experiments.sm120_schedule.benchmark import (
    THREADS, TUNED, checked_launches, compile_baseline, load_images, metrics,
)
from sassllvm import compile_ir
from sassllvm.compiler import find_llc
from sassllvm.render import attach_controls

NAME = 'global_tickets'
GRIDS = (64, 1024, 8192)
STALL_MASK, WAITS_MASK = 15 << 41, 63 << 52


def retime(tuned, sites, wait_after):
    """Give the first three requests at least two cycles and add only write-SB waits."""
    controls = [i.complete_controls() for i in tuned.instructions]
    for n, (pc, after) in enumerate(zip(sites[:-1], sites[1:], strict=True), 1):
        if controls[pc].wr_sb == 7 or controls[pc].wr_sb in controls[after].req_bits:
            raise ValueError('the expected overlap is absent')
        controls[pc].stall = max(controls[pc].stall, 2)
        if n in wait_after:
            controls[after].req_bits |= {controls[pc].wr_sb}
    alt = tuned._with_controls(controls)
    alt.verify_schedule(latency_profile=TUNED)
    return alt


def images_for_order(case, dump_dir):
    text = (HERE / 'ticket_overlap.ll').read_text()
    result = compile_ir(text, schedule_mode='tuned')
    case['ir_sha256'] = sha256(text.encode()).hexdigest()
    tuned = result.machine
    tuned.verify_schedule(latency_profile=TUNED)
    atoms = [i for i in tuned.instructions if i.mnemonic == 'ATOMG'][:4]
    sites = [i.id for i in atoms]
    if (len(atoms) != 4 or sites != list(range(sites[0], sites[0]+4))
            or len({i.slots['Ra'] for i in atoms}) != 1
            or any(i.guard is not None or '.ADD.' not in i.opcode for i in atoms)):
        raise ValueError('expected four consecutive, unconditional increments with one address')
    case['requests'] = sites
    versions = {'llvm_tuned': tuned, 'spaced': retime(tuned, sites, ()),
                'paired': retime(tuned, sites, (2,)), 'serial': retime(tuned, sites, (1, 2, 3))}
    plain = re.sub(r';\[[^\]\n]+\]', ';', result.sass)
    images = {}
    case['direct'] = {}
    for key, machine in versions.items():
        sass = attach_controls(plain, machine)
        built = assemble_kernel(sass, arch='sm120', strict_deps=True)
        if built.encoded != machine.encode() or (machine is tuned and built.code != result.cubin):
            raise AssertionError(f'{key} round trip failed')
        for pc, ((lo, hi), (base, high)) in enumerate(zip(built.encoded, tuned.encode(), strict=True)):
            mask = (STALL_MASK if pc in sites[:-1] else 0) | (WAITS_MASK if pc in sites[1:] else 0)
            if lo != base or (hi ^ high) & ~mask:
                raise AssertionError(f'{key} changed an unrelated bit at i{pc}')
        images[key] = built.code
        case['direct'][key] = dict(sha256=sha256(built.code).hexdigest(),
                                   **metrics(machine, tuned, (0, len(built.encoded))))
        if dump_dir:
            (dump_dir / f'{NAME}.{key}.sass').write_text(sass)
    return images


def run(modules, grid, shift, timing=None):
    count = grid * THREADS
    width = 1 << shift
    # One counter returns a permutation of 0 .. 4*width-1. All counters
    # in one warp are reduced together after the final increment.
    total = (32 // width) * sum(range(4 * width))
    expected = struct.pack('<I', total) * count
    # Allocate the same workspace size at every contention level. Timed
    # variants share exactly one input pointer and must restore all words.
    return checked_launches(modules, NAME, grid, [bytes(4 * count)],
                            lambda out, src: [out, src, shift], expected, timing=timing,
                            workspace='restored' if timing else 'private')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--pairs', type=int, default=13)
    parser.add_argument('--batch', type=int, default=6)
    parser.add_argument('--seed', type=int, default=317)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--dump-dir', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--static-only', action='store_true')
    mode.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    if min(args.pairs, args.batch) < 1:
        parser.error('pairs and batch must be positive')
    if args.dump_dir:
        args.dump_dir.mkdir(parents=True, exist_ok=True)
    images, report = compile_baseline(HERE / 'ticket_overlap.cu', [NAME], [], args.dump_dir, args)
    case = report['cases'].pop(NAME)
    images.update(images_for_order(case, args.dump_dir))
    driver = find_llc()
    report.update(suite='atomic_overlap', counter_layout='shared',
                  driver_sha256=sha256(Path(shutil.which(driver) or driver).read_bytes()).hexdigest(),
                  replicas={'native_copy': 'native', 'serial_copy': 'serial', 'llvm_tuned_copy': 'llvm_tuned'})
    print('ATOMG sites', case['requests'], flush=True)
    for key, data in case['direct'].items():
        print(f'{key} changed={data["changed"]} stalls={data["stalls"]} waits={data["req"]}')
    if not args.static_only:
        modules = load_images(images, report)
        for key, original in report['replicas'].items():
            modules[key] = CudaModule(images[original])
    rng = random.Random(args.seed)
    for shift in range(6):
        width = 1 << shift
        label = f'lanes_{width}'
        study = report['cases'][label] = dict(case, lanes_per_counter=width)
        if args.static_only:
            continue
        for grid in (1, 3, 17):
            run(modules, grid, shift)
        if args.verify_only:
            run(modules, 1024, shift)
            print(f'{label} CPU and GPU references and guards passed', flush=True)
            continue
        results = study['timings'] = {}
        for grid in GRIDS:
            timing = dict(pairs=args.pairs, batch=args.batch, seed=rng.getrandbits(32))
            versions = run(modules, grid, shift, timing)
            results[str(grid)] = dict(active=grid * THREADS, versions=versions)
            print(f'{width:2d} lanes {grid:5d} CTAs',
                  *(f'{k}={v["ratio"]:.3f}' for k, v in versions.items() if k != 'native'), flush=True)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
