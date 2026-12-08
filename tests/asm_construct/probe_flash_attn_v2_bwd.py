"""Reschedule one fixed FlashAttention v2 backward kernel from an sm120 cubin."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import import_sass
from cutlass_completion import schedule_native_protocol
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin, lift_function, normalize_source
from test_reschedule_cubin import CONTROL, replace_words


DEFAULT_SYMBOL = (
    "_ZN5flash44flash_bwd_dq_dk_dv_loop_seqk_parallel_kernel"
    "I23Flash_bwd_kernel_traitsILi64ELi64ELi128ELi8ELi2ELi4ELi4ELb1ELb0"
    "EN7cutlass6half_tE19Flash_kernel_traitsILi64ELi64ELi128ELi8ES3_E"
    "ELb0ELb0ELb0ELb0ELb1ELb1ELb0EEEvNS_16Flash_bwd_paramsE"
)


def same_noncontrol(got, want):
    return got[0] == want[0] and not ((got[1] ^ want[1]) & ~CONTROL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--symbol", default=DEFAULT_SYMBOL)
    parser.add_argument("--reuse", choices=("off", "preserve", "planned"),
                        default="planned")
    args = parser.parse_args()
    if args.native.resolve() == args.output.resolve():
        parser.error("input and output paths must be distinct")

    candidates = [f for f in dump_cubin(str(args.native)) if args.symbol in f.name]
    if len(candidates) != 1:
        raise ValueError(f"expected one matching kernel, got {len(candidates)}")
    raw, = candidates
    section = load_kernel(str(args.native), raw.name)
    function = import_sass(normalize_source(lift_function(raw)), controls="observed")
    for got, want in zip(function.encode(), section.words, strict=True):
        if not same_noncontrol(got, want):
            raise AssertionError("lifted words differ from native section")

    scheduled = schedule_native_protocol(function, args.reuse)
    words = scheduled.encode()
    for got, want in zip(words, section.words, strict=True):
        if not same_noncontrol(got, want):
            raise AssertionError("non-control word changed")
    args.output.write_bytes(replace_words(args.native.read_bytes(), section, words))
    changed = sum(got != want for got, want in zip(words, section.words, strict=True))
    print(f"{len(words)} instructions, {changed} controls changed, reuse={args.reuse}")


if __name__ == "__main__":
    main()
