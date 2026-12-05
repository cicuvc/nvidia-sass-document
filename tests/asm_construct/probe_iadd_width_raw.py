"""Compare register-register IADD RAW gaps for 32-bit and carry-producing 64-bit sums."""
import tempfile
from pathlib import Path

from probe_alu_to_imad_raw import SETTLE, loop_program
from probe_fixed_raw_mio_return import native_template
from probe_scalar_raw_chain_recheck import warp_samples


def main():
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), '/usr/local/cuda-13.4/bin/ptxas')
    seed, increment = 0x01234567fff00000, 0x1ffffffff
    setup = [f'MOV32I R{reg}, {value:#x};{SETTLE}' for reg, value in
             [(24, increment & 0xffffffff), (25, increment >> 32), (51, seed >> 32)]]
    for wide, word in [(False, 0), (True, 0), (True, 1)]:
        add = ('IADD.64 {R%d,R%d}, {R%d,R%d}, {R24,R25}' if wide else
               'IADD R%d, R%d, R24')
        producer = add % ((40, 41, 50, 51) if wide else (40, 50))
        consumer = add % ((50, 51, 40, 41) if wide else (50, 40))
        # 16 pairs per iteration, 8 iterations. ADD of 0x1_ffffffff
        # forces the low half to carry on each step for this seed.
        expected = ((seed + 256 * increment) >> (32 * word)) & 0xffffffff
        for gap in (3, 4, 5, 6, 8):
            correct = 0
            for pad in range(4):
                lines = loop_program(producer, consumer, gap, seed & 0xffffffff, setup, pad, loops=8)
                if word:
                    lines = [s.replace('], R50;', '], R51;') for s in lines]
                hist = warp_samples(template, lines, 4, expected)
                correct += sum(n for _, _, failed, n in hist if not failed)
            print(f'{64 if wide else 32}-bit word {word}, gap {gap}: {correct}/16 full warps correct', flush=True)
            if gap == 8:
                assert correct == 16


if __name__ == '__main__':
    main()
