"""Sweep arithmetic-to-SHFL timing using isolated, data-only sm_120 probes."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_kernel, import_sass
from assembler.sass_schedule import _bracket
from experiments.sm120_schedule.benchmark import CONTROL_MASK, GUARD, KERNEL


# (arithmetic destination, shuffle destination). Arithmetic reads R8, R9.
LAYOUTS = ((8, 8), (9, 9), (12, 14), (13, 15))
MASKS = (0, 1, 3, 7, 8, 15, 16, 31)
PITCH = 128


def program(op):
    # Compute the only memory address before all probes. None of the varied
    # data reaches a guard, branch, address calculation or memory descriptor.
    lines = ['#fn exchange(out<8>) {', 'S2R R0,SR_TID.X;',
             'LDC.64 {R2,R3},#param(out);',
             'IMAD.WIDE.U32 {R2,R3},R0,4,{R2,R3};',
             'MOV32I R18,0x3f800000;']
    cases = []
    for d, out in LAYOUTS:
        for mask in MASKS:
            if op == 'FADD':
                lines += ['IMAD R8,R0,0x4000,R18;', 'MOV32I R9,0x40000000;']
            else:
                lines += ['MOV R8,R0;', 'MOV32I R9,37;']
            if d not in (8, 9):
                lines.append(f'MOV32I R{d},0xdeadbeef;')
            lines.extend([
                'NOP;',  # W15 before every measured producer
                {'IMAD': f'IMAD R{d},R8,2,R9;', 'LEA': f'LEA R{d},R8,R9,1;',
                 'FADD': f'FADD R{d},R8,R9;'}[op],
                f'SHFL.BFLY PT,R{out},R{d},{mask},31;',
                f'MOV R20,R{out};',
                f'STG.E [{{R2,R3}}+{4*PITCH*len(cases)}],R20;',
            ])
            cases.append((d, out, mask))
    return '\n'.join([*lines, 'EXIT;', '}']), cases


def image(schedule, text, count, stall, end_group):
    controls = [i.complete_controls() for i in schedule.instructions]
    sites = [i.id-1 for i in schedule.instructions if i.mnemonic == 'SHFL']
    if len(sites) != count:
        raise AssertionError('incorrect number of probes')
    for pc in sites:
        if (schedule.instructions[pc-1].mnemonic != 'NOP' or controls[pc].req_bits
                or controls[pc+1].req_bits or controls[pc].batch_t):
            raise AssertionError(f'unexpected timing dependencies at i{pc}')
        controls[pc-1].stall, controls[pc-1].yield_val = 15, 1
        controls[pc].stall, controls[pc].yield_val = stall, end_group
    if stall == 5:
        schedule._with_controls(controls).verify_schedule(latency_profile=KERNEL)
    stream = iter(_bracket(c) for c in controls)
    explicit = re.sub(';', lambda _: ';' + next(stream), text)
    result = assemble_kernel(explicit, strict_deps=True)
    editable = set(sites) | {pc-1 for pc in sites}
    for pc, ((lo, hi), (base, high)) in enumerate(zip(result.encoded, schedule.encode(), strict=True)):
        mask = CONTROL_MASK if pc in editable else 0
        if lo != base or (hi ^ high) & ~mask:
            raise AssertionError(f'i{pc}: altered the fixed probe')
    return result.code


def run(module, op, cases, reps):
    size = 4*PITCH*len(cases)
    ptr = module.devmem_alloc(size + 2*len(GUARD))
    failures = 0
    first = None
    try:
        for threads in (32, 128):
            expected = bytearray(b'\xad' * size)
            for j, (_, _, mask) in enumerate(cases):
                for lane in range(threads):
                    k = lane ^ mask
                    offset = 4*(PITCH*j+lane)
                    if op == 'FADD':
                        struct.pack_into('<f', expected, offset, 3.0 + k/512)
                    else:
                        struct.pack_into('<I', expected, offset, 2*k + 37)
            for _ in range(reps):
                module.device_write(ptr, GUARD + b'\xad' * size + GUARD)
                module.launch('exchange', grid=(1,), block=(threads,), args=[ptr + len(GUARD)])
                module.synchronize()
                data = module.device_read(ptr, size + 2*len(GUARD))
                if data[:len(GUARD)] != GUARD or data[-len(GUARD):] != GUARD:
                    raise AssertionError('write outside the independent address range')
                actual = data[len(GUARD):-len(GUARD)]
                if actual != expected:
                    failures += 1
                    if first is None:
                        i = next(i for i in range(0, size, 4) if actual[i:i+4] != expected[i:i+4])
                        case, lane = divmod(i//4, PITCH)
                        first = dict(threads=threads, lane=lane, layout_and_mask=cases[case],
                                     actual=hex(struct.unpack_from('<I', actual, i)[0]),
                                     expected=hex(struct.unpack_from('<I', expected, i)[0]))
    finally:
        module.devmem_free(ptr)
    return dict(failed_launches=failures, launches=2*reps, first=first)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--reps', type=int, default=4)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    if args.reps < 1:
        parser.error('--reps must be positive')
    records = []
    for op in ('IMAD', 'LEA', 'FADD'):
        text, cases = program(op)
        schedule = import_sass(text).schedule(latency_profile=KERNEL)
        for stall in (5, 4, 3, 2):
            for end_group in (0, 1):
                cubin = image(schedule, text, len(cases), stall, end_group)
                module = CudaModule(cubin)
                result = run(module, op, cases, args.reps)
                records.append(dict(op=op, stall=stall, end_group=end_group,
                                    sha256=sha256(cubin).hexdigest(), **result))
                print(f'{op:4s} W{stall} end_group={end_group} '
                      f'{result["failed_launches"]}/{result["launches"]} failures', flush=True)
    if args.json:
        args.json.write_text(json.dumps(dict(device=module.device_name, records=records), indent=2) + '\n')
    if any(r['failed_launches'] for r in records if r['stall'] == 5):
        raise AssertionError('W5 forwarding failed')


if __name__ == '__main__':
    main()
