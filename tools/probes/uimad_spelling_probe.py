#!/usr/bin/env python3
"""Settle what a bare ``UIMAD`` (no modifier) means, from the toolchain itself.

``notes/sm90/instr/uimad.md`` once claimed that plain ``UIMAD`` selects the **HI** variant
(0x12a6), reasoning from the sm_120 ISA dump's FORMAT defaults.  The observable convention is
the opposite, and this probe shows it without a GPU:

* the repo assembler encodes bare ``UIMAD`` and ``UIMAD.LO`` to the *same* word (0x…72a4);
* ``cuobjdump -sass`` prints ``0x12a4`` as bare ``UIMAD`` and ``0x12a6`` as ``UIMAD.HI``.

It also runs the same check for ``IMAD``, whose bare spelling is ``LO`` on every dump.

Usage::

    python3 tools/probes/uimad_spelling_probe.py [--cuda-bin DIR] [--keep]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from assembler import assemble, assemble_flat  # noqa: E402

SRC = '''#fn k() {
    UIMAD UR4, UR6, UR7, UR8;[7:7:{}:5:1]
    UIMAD.LO UR4, UR6, UR7, UR8;[7:7:{}:5:1]
    UIMAD.HI UR4, UR6, UR7, UR8;[7:7:{}:5:1]
    IMAD R4, R6, R7, R8;[7:7:{}:5:1]
    IMAD.LO R4, R6, R7, R8;[7:7:{}:5:1]
    EXIT;[7:7:{}:5:1]
}
'''

CASES = [
    ("bare UIMAD", "UIMAD UR4, UR6, UR7, UR8;[7:7:{}:5:1]"),
    ("UIMAD.LO", "UIMAD.LO UR4, UR6, UR7, UR8;[7:7:{}:5:1]"),
    ("UIMAD.HI", "UIMAD.HI UR4, UR6, UR7, UR8;[7:7:{}:5:1]"),
    ("bare IMAD", "IMAD R4, R6, R7, R8;[7:7:{}:5:1]"),
    ("IMAD.LO", "IMAD.LO R4, R6, R7, R8;[7:7:{}:5:1]"),
]

RE_LINE = re.compile(r"^\s*/\*[0-9a-f]+\*/\s+([A-Z][A-Z0-9._]*)\s*(.*?);\s*/\*\s*(0x[0-9a-f]+)",
                     re.MULTILINE)


def find_tool(bindir: str | None, name: str) -> str:
    if bindir:
        candidate = os.path.join(bindir, name + (".exe" if os.name == "nt" else ""))
        if os.path.exists(candidate):
            return candidate
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found; pass --cuda-bin <CUDA bin directory>")
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cuda-bin", metavar="DIR")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)
    cuobjdump = find_tool(args.cuda_bin, "cuobjdump")

    print("assembler encoding (opcode = low 13 bits of the lo64 word):")
    encodings: dict[str, int] = {}
    for name, text in CASES:
        enc = assemble_flat(text)
        if not enc:
            raise SystemExit(f"assembler produced no word for {name!r}")
        opcode = enc[0][0] & 0x1FFF
        encodings[name] = opcode
        print(f"  {name:12s} -> 0x{enc[0][0]:016x}  opcode 0x{opcode:04x}")

    out_dir = tempfile.mkdtemp(prefix="uimad-spelling-")
    cubin = os.path.join(out_dir, "probe.cubin")
    with open(cubin, "wb") as fh:
        fh.write(assemble(SRC, kernel_name="k"))
    import subprocess
    sass = subprocess.run([cuobjdump, "-sass", cubin], capture_output=True, text=True)
    if sass.returncode != 0:
        raise SystemExit(f"cuobjdump failed:\n{sass.stdout}\n{sass.stderr}")

    print("\ndisassembler spelling (word in the trailing comment):")
    for mnemonic, rest, word in RE_LINE.findall(sass.stdout):
        if mnemonic.split(".")[0] not in ("UIMAD", "IMAD"):
            continue
        opcode = int(word, 16) & 0x1FFF if len(word) <= 18 else None
        print(f"  {mnemonic:10s} {rest.strip():28s} word {word}  opcode 0x{opcode:04x}"
              if opcode is not None else f"  {mnemonic:10s} {rest.strip():28s} word {word}")

    if args.keep:
        print(f"\nkept: {out_dir}")
    else:
        shutil.rmtree(out_dir, ignore_errors=True)

    plain_lo = encodings["bare UIMAD"] == encodings["UIMAD.LO"] == 0x12A4
    plain_imad = encodings["bare IMAD"] == encodings["IMAD.LO"] == 0x1224
    print("\nconclusion: bare UIMAD == LO == 0x12a4 (and bare IMAD == LO == 0x1224)"
          if plain_lo and plain_imad else
          "\nconclusion: unexpected encoding — inspect the table above")
    return 0 if plain_lo and plain_imad else 1


if __name__ == "__main__":
    raise SystemExit(main())
