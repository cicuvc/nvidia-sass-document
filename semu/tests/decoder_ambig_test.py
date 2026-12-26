#!/usr/bin/env python3
"""Decoder ambiguity + reserved-bit test (CTest 'decoder_ambig').

Phase 1 exit-criterion verification for high-overlap opcodes:

  1. every F2FP/F2I/BAR/CCTL/PLOP3/PSETP (and other) corpus word decodes
     UNIQUELY (the discriminator/enum-membership logic must not regress);
  2. flipping a *reserved* bit -- one not covered by any encoding field of any
     candidate variant at that opcode -- must NOT silently match a different
     variant: the decode must be illegal or ambiguous, never a wrong unique
     decode.

Operand/discriminator/opcode bits ARE covered by fields, so flipping them may
legitimately produce a different valid instruction; those flips are not errors.

Usage:
    decoder_ambig_test.py <semu binary> <corpus json> <sm120.json>
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

GEN_CORPUS = Path(__file__).resolve().parent.parent / "tools" / "gen_corpus.py"


def field_ranges(v):
    """Flatten a variant's encoding field bit ranges into a set of bits."""
    bits = set()
    for f in v["encoding"]:
        for hi, lo in f["targets"]:
            for b in range(lo, hi + 1):
                bits.add(b)
    return bits


def load_corpus(path: Path) -> list:
    if path.is_file():
        return json.load(open(path))
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "corpus.json"
        subprocess.run([sys.executable, str(GEN_CORPUS),
                        "--db", str(Path(__file__).resolve().parents[2] /
                                    "sm120.json"),
                        "--out", str(out)],
                       check=True, capture_output=True)
        return json.load(open(out))


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: decoder_ambig_test.py <semu> <corpus> <db>",
              file=sys.stderr)
        return 2
    semu = Path(sys.argv[1])
    corpus = load_corpus(Path(sys.argv[2]))
    db = json.load(open(sys.argv[3]))

    # opcode -> union of bits covered by ANY candidate variant's fields
    covered_by_op = {}
    for v in db["variants"]:
        covered_by_op.setdefault(int(v["opcode"]), set()).update(
            field_ranges(v))

    focus = {"F2FP", "F2I", "BAR", "CCTL", "PLOP3", "PSETP", "HMMA", "QMMA",
             "IMAD", "IADD3", "LDG", "STG", "ATOM", "HFMA2", "ISETP"}
    focus_rows = [r for r in corpus
                  if r["encoded"] and r["mnemonic"] in focus]

    # 1. focus-set unique decode
    words = "\n".join(f"{r['lo']} {r['hi']}" for r in focus_rows) + "\n"
    proc = subprocess.run([str(semu), "disasm"], input=words, text=True,
                          capture_output=True)
    lines = proc.stdout.splitlines()
    if len(lines) != len(focus_rows):
        raise SystemExit(f"received {len(lines)} results for {len(focus_rows)} words")
    bad = 0
    for r, line in zip(focus_rows, lines):
        if not line.startswith("OK"):
            print(f"  {r['variant_class']}: {line.split(chr(9))[0]}",
                  file=sys.stderr)
            bad += 1
    if bad:
        print(f"FAIL: {bad}/{len(focus_rows)} focus words not unique",
              file=sys.stderr)
        return 1

    # 2. reserved-bit flips: only bits NOT covered by any candidate field.
    # A truly reserved bit must not change the decode at all (it is read by no
    # field and no legality condition); if the flipped word decodes differently
    # the decoder is reading a bit it should not (or the spec data does).
    flips_ill = flips_same = flips_ambig = flips_other = 0
    flip_bad = []
    # Use the same batch interface for the perturbed words. Starting a new
    # process (and initializing all host-side ISA maps) for each bit makes
    # this test particularly expensive in sanitizer builds.
    sample = list(zip(focus_rows, lines))[::max(1, len(focus_rows) // 60)][:60]
    flips = []
    for r, original in sample:
        covered = covered_by_op[int(r["opcode"])]
        lo, hi = r["lo"], r["hi"]
        ref = original.split("\t", 2)[1]
        for bit in range(128):
            if bit in covered:
                continue
            nlo = lo ^ (1 << bit) if bit < 64 else lo
            nhi = hi ^ (1 << (bit - 64)) if bit >= 64 else hi
            flips.append((ref, bit, nlo, nhi))
    words = "".join(f"{lo} {hi}\n" for _, _, lo, hi in flips)
    proc = subprocess.run([str(semu), "disasm"], input=words, text=True,
                          capture_output=True)
    results = proc.stdout.splitlines()
    if len(results) != len(flips):
        raise SystemExit(f"received {len(results)} results for {len(flips)} bit flips")
    for (ref, bit, _, _), result in zip(flips, results):
        parts = result.split("\t", 2)
        if parts[0] == "ILLEGAL":
            flips_ill += 1
        elif parts[0] == "AMBIG":
            flips_ambig += 1
        elif parts[0] == "OK" and parts[1] == ref:
            flips_same += 1
            continue
        else:
            flips_other += 1
        if len(flip_bad) < 10:
            flip_bad.append((ref, bit, parts[0], result))
    if flip_bad:
        print("reserved-bit flip matched a DIFFERENT variant (must not):",
              file=sys.stderr)
        for cls, bit, got, dis in flip_bad:
            print(f"  {cls}: flip reserved bit {bit} -> {got}: {dis}",
                  file=sys.stderr)
        print(f"FAIL: {len(flip_bad)} reserved-bit flip(s) mis-decoded",
              file=sys.stderr)
        return 1

    print(f"OK: {len(focus_rows)} focus words unique; "
          f"{len(sample)} "
          f"sample words, reserved-bit flips -> {flips_ill} illegal, "
          f"{flips_same} same, {flips_ambig} ambiguous, {flips_other} other")
    return 0


if __name__ == "__main__":
    sys.exit(main())
