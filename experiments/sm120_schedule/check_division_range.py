"""CPU-only check of two fast-path predicates on the chained FP32 divide inputs."""

from argparse import ArgumentParser
from random import Random


def fractions(n, seed):
    # Independent sample from the same [0.5, 2) distribution as refine.py.
    rng = Random(seed)
    x, y = [bytearray(rng.randbytes(4 * n)) for _ in range(2)]
    for data in (x, y):
        data[3::4] = b'\x3f' * n
    xf, yf = memoryview(x).cast('f'), memoryview(y).cast('f')
    xi, yi = memoryview(x).cast('I'), memoryview(y).cast('I')
    for step in range(1, 9):
        flags = []
        for i in range(n):
            dx = (2 * xi[i] + 0xbf000000) & 0xffffffff
            dy = (2 * yi[i] + 0xbf000000) & 0xffffffff
            if max(dx, dy) >= 0x7c000000:
                raise AssertionError('unexpected input outside the normal path')
            flags.append((dx | dy) >= 0x7c000000)
            xf[i] /= yf[i]  # Store the FP32 result before the next test.
        warps = sum(any(flags[i:i+32]) for i in range(0, n, 32))
        yield step, sum(flags) / n, warps * 32 / n


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=int, default=317)
    parser.add_argument('--warps', type=int, default=4096)
    args = parser.parse_args()
    if args.warps < 1:
        parser.error('--warps must be positive')
    print('round\tOR lanes slow\tOR warps with slow lanes\tUMAX lanes slow')
    for step, lanes, warps in fractions(32 * args.warps, args.seed):
        print(f'{step}\t{lanes:.4%}\t{warps:.4%}\t0.0000%')


if __name__ == '__main__':
    main()
