#!/usr/bin/env python3
"""Compare sm_120 FP32 division and square root against host FP32 operations.

Run at the repository root with an sm_120 GPU and a C compiler. The default
test covers 50,331,648 inputs per operation. Use --all-sqrt to check the
square root of every FP32 input bit pattern. A batch owns 24 MiB on device.
"""
import argparse
import sys
import tempfile

from differential import check, reference


SAMPLES = 1 << 21
CASES = ("random bit patterns", "[1, 2)", "positive subnormals and zero",
         "[2, 4)", "smallest normal exponent")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", choices=("default", "tuned"), default="tuned")
    parser.add_argument("--all-sqrt", action="store_true",
                        help="test sqrt only, sweeping all 2^32 input bit patterns")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        lib = reference(directory, "reference.c")
        if args.all_sqrt:
            cases = [(5, f"bits {n:x}0000000..{n:x}fffffff", n << 28, (1 << 28)//SAMPLES)
                     for n in range(16)]
            return int(check(lib, args.schedule, "sqrt", "float", SAMPLES, cases) != 0)
        cases = [(mode, name, 0, 8 if mode == 0 else 4) for mode, name in enumerate(CASES)]
        return int(sum(check(lib, args.schedule, op, "float", SAMPLES, cases)
                       for op in ("fdiv", "sqrt")) != 0)


if __name__ == "__main__":
    sys.exit(main())
