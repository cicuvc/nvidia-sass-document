"""Separate scoreboard grouping, load-issue gaps and the IMAD tail of short_mix."""
from hashlib import sha256
import re

from assembler import assemble_kernel
from experiments.sm120_schedule import packed
from experiments.sm120_schedule.benchmark import TUNED, metrics
from sassllvm import compile_ir
from sassllvm.render import attach_controls

GRIDS = {'short_mix': (64, 128, 256, 384, 512, 640, 768, 1024, 2048, 4096, 32768)}
STALL = 15 << 41
SCOREBOARDS = (7 << 46) | (7 << 49) | (63 << 52)


def _variants(base, tuned):
    """Swap independent fields only. Default claims can require two-cycle LDGs."""
    masks = []
    stalls = {'LDG': [], 'IMAD': []}
    for pc, (a, b) in enumerate(zip(base.encode(), tuned.encode(), strict=True)):
        op = base.instructions[pc].mnemonic
        mask = STALL if op in stalls else 0
        if a[0] != b[0] or (a[1] ^ b[1]) & ~(mask | SCOREBOARDS):
            raise ValueError(f'unexpected non-probe bit change at i{pc}')
        masks.append((op, mask))
        if (a[1] ^ b[1]) & STALL:
            stalls[op].append(pc)
    if not all(stalls.values()) or sum(i.mnemonic == 'LDG' for i in base.instructions) != 16:
        raise ValueError('the expected load or multiply-add stall differences are missing')

    # Loading the short tuned LDG stalls under the original claims can violate
    # the claim-to-wait distance, so never construct that combination.
    layouts = [('base', base, False), ('waits', tuned, False), ('grouped', tuned, True)]
    for label, schedule, short_loads in layouts:
        for short_math in (False, True):
            name = label + ('_short' if short_math else '_long')
            if label == 'base' and not short_math:
                name = 'llvm_default'
            if label == 'grouped' and short_math:
                name = 'llvm_tuned'
            controls = [i.complete_controls() for i in schedule.instructions]
            for pc, (op, mask) in enumerate(masks):
                if mask:
                    short = short_loads if op == 'LDG' else short_math
                    origin = tuned if short else base
                    controls[pc].stall = origin.instructions[pc].controls['stall']
            candidate = schedule._with_controls(controls)
            candidate.verify_schedule(latency_profile=TUNED)
            for pc, ((lo, hi), (old_lo, old_hi)) in enumerate(
                    zip(candidate.encode(), schedule.encode(), strict=True)):
                if lo != old_lo or (hi ^ old_hi) & ~masks[pc][1]:
                    raise ValueError(f'{name} changed more than the allowed stalls at i{pc}')
            yield name, candidate


def paired_images(name, case, dump_dir):
    text = packed.source(name)
    base, tuned = [compile_ir(text, schedule_mode=mode) for mode in ('default', 'tuned')]
    if base.ids != tuned.ids or base.padding or tuned.padding:
        raise ValueError('expected matching instruction IDs without generated padding')
    original = {'llvm_default': base.cubin, 'llvm_tuned': tuned.cubin}
    case['ir_sha256'] = sha256(text.encode()).hexdigest()
    case['direct'] = {}
    images = {}
    plain = re.sub(r';\[[^\]\n]+\]', ';', base.sass)
    if dump_dir:
        (dump_dir / f'{name}.ll').write_text(text)
    for label, machine in _variants(base.machine, tuned.machine):
        sass = attach_controls(plain, machine)
        built = assemble_kernel(sass, arch='sm120', strict_deps=True)
        if built.encoded != machine.encode() or (label in original and built.code != original[label]):
            raise AssertionError(f'{label} failed the exact round-trip check')
        images[label] = built.code
        case['direct'][label] = dict(
            sha256=sha256(built.code).hexdigest(), usage=base.allocation.usage,
            instructions=len(machine.instructions),
            **metrics(machine, base.machine, (0, len(machine.instructions))),
        )
        data = case['direct'][label]
        print(f"{name} {label} changed={data['changed']} stalls={data['stalls']} waits={data['req']}")
        if dump_dir:
            (dump_dir / f'{name}.{label}.sass').write_text(sass)
    if len(set(images.values())) != len(images):
        raise ValueError('expected six distinct timing variants')
    return images
