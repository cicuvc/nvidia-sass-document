#!/usr/bin/env python3
"""Compare sm_120 binary64 division and square root with host double operations.

Each operation uses 16,777,216 inputs in 24 MiB device batches. The exponent
grid covers every combination of the two 11-bit fields. Rounding and
underflow cases also expose the low mantissa and the last bits before ties.
"""
import argparse
import sys
import tempfile

from differential import check, reference


SAMPLES = 1 << 20
CASES = ("random bit patterns", "low exponents", "near powers of two", "exponent grid")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", choices=("default", "tuned"), default="tuned")
    args = parser.parse_args()
    cases = [(mode, name, 0, 4) for mode, name in enumerate(CASES)]
    with tempfile.TemporaryDirectory() as directory:
        lib = reference(directory, "reference64.c")
        return int(sum(check(lib, args.schedule, op, "double", SAMPLES, cases)
                       for op in ("fdiv", "sqrt")) != 0)


if __name__ == "__main__":
    sys.exit(main())
