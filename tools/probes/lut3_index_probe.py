#!/usr/bin/env python3
"""Recover the LOP3 LUT index convention from the installed CUDA toolchain.

``notes/sm90/instr/lop3.md`` states that bit *i* of the LUT immediate answers the inputs
``((i&4)?first, (i&2)?second, (i&1)?third)`` in the **printed SASS operand order**.  That is
easy to get backwards, because ptxas freely swaps the two register sources when the swap lets
it reuse a table — it emits PTX ``a & ~b`` as ``LOP3.LUT Rd, Rb, Ra, RZ, 0x0c``.

This probe compiles *one known boolean function per kernel*, runs ``ptxas -arch=sm_120`` and
reads the emitted ``LOP3.LUT`` back: it maps the emitted sources to the kernel parameters,
evaluates the emitted table under the documented convention, and compares the result with the
intended truth table.  A pass means the convention and the emission agree, operand swaps
included.  Cases that ptxas splits over several instructions are reported as unverifiable
instead of failing.

Needs only the CUDA toolkit (ptxas + cuobjdump); no GPU and no driver.

Usage::

    python3 tools/probes/lut3_index_probe.py [--cuda-bin DIR] [--keep]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import tempfile
from typing import Callable

#: name, PTX body (writes ``%d``), intended function f(a, b, c) -> 0/1
CASES: list[tuple[str, str, Callable[[int, int, int], int]]] = [
    ("A & B", "and.b32 %d, %a, %b;", lambda a, b, c: a & b),
    ("~A & B", "not.b32 %t, %a;\n    and.b32 %d, %b, %t;", lambda a, b, c: (1 - a) & b),
    ("A & ~B", "not.b32 %t, %b;\n    and.b32 %d, %a, %t;", lambda a, b, c: a & (1 - b)),
    ("~A", "not.b32 %d, %a;", lambda a, b, c: 1 - a),
    ("A & (B | C)", "or.b32 %t, %b, %c;\n    and.b32 %d, %a, %t;",
     lambda a, b, c: a & (b | c)),
    ("A | (B & C)", "and.b32 %t, %b, %c;\n    or.b32 %d, %a, %t;",
     lambda a, b, c: a | (b & c)),
    ("A ^ (B | C)", "or.b32 %t, %b, %c;\n    xor.b32 %d, %a, %t;",
     lambda a, b, c: a ^ (b | c)),
    ("majority(A,B,C)",
     "and.b32 %t1, %a, %b;\n    and.b32 %t2, %a, %c;\n    and.b32 %t3, %b, %c;\n"
     "    or.b32 %t1, %t1, %t2;\n    or.b32 %d, %t1, %t3;",
     lambda a, b, c: int(a + b + c >= 2)),
]

PTX_HEAD = """.version 8.8
.target sm_120
.address_size 64

.visible .entry lut(
    .param .u64 p,
    .param .u32 a,
    .param .u32 b,
    .param .u32 c
)
{{
    .reg .b32 %a, %b, %c, %t, %t1, %t2, %t3, %d;
    .reg .b64 %rd;
    ld.param.u64 %rd, [p];
    ld.param.u32 %a, [a];
    ld.param.u32 %b, [b];
    ld.param.u32 %c, [c];
    {body}
    st.global.u32 [%rd], %d;
    ret;
}}
"""

RE_LOP3 = re.compile(r"LOP3\.LUT\s+(.*?);")
RE_LOAD = re.compile(r"LDC(U)?(?:\.(64|128))?\s+((?:U)?R)(\d+),\s*c\[0x0\]\[0x([0-9a-fA-F]+)\]")
#: kernel parameter offsets for ``lut(p<8>, a<4>, b<4>, c<4>)``.
PARAM_OFFSETS = {0x388: "A", 0x38C: "B", 0x390: "C"}


def find_tool(bindir: str | None, name: str) -> str:
    if bindir:
        candidate = os.path.join(bindir, name + (".exe" if os.name == "nt" else ""))
        if os.path.exists(candidate):
            return candidate
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"{name} not found; pass --cuda-bin <CUDA bin directory>")
    return found


def run(cmd: list[str]) -> str:
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(cmd)} failed:\n{done.stdout}\n{done.stderr}")
    return done.stdout


def register_values(sass: str) -> dict[str, str]:
    """Map parameter registers to 'A'/'B'/'C' from the constant-bank loads.

    The load width decides which register holds which parameter (ptxas may read ``a``+``b``
    as one 64-bit constant read and ``c`` separately, or move one of them into the uniform
    path with ``LDCU``).
    """
    mapping: dict[str, str] = {}
    for match in RE_LOAD.finditer(sass):
        width = {"64": 8, "128": 16}.get(match.group(2) or "", 4)
        base = int(match.group(5), 16)
        prefix, first = match.group(3), int(match.group(4))
        for word in range(width // 4):
            key = PARAM_OFFSETS.get(base + 4 * word)
            if key:
                mapping[f"{prefix}{first + word}"] = key
    return mapping


def evaluate(lut: int, sources: list[str], known: dict[str, str]) -> list[int] | None:
    """Truth table of the emitted (LUT, printed source order); None if a source is unknown."""
    out = []
    for index in range(8):
        a, b, c = (index >> 2) & 1, (index >> 1) & 1, index & 1
        bits = []
        for reg in sources:
            if reg in ("RZ", "URZ"):
                bits.append(0)
            elif reg in known:
                bits.append({"A": a, "B": b, "C": c}[known[reg]])
            else:
                return None
        out.append((lut >> ((bits[0] << 2) | (bits[1] << 1) | bits[2])) & 1)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cuda-bin", metavar="DIR")
    ap.add_argument("--keep", action="store_true", help="keep the generated PTX/cubins")
    args = ap.parse_args(argv)
    ptxas = find_tool(args.cuda_bin, "ptxas")
    cuobjdump = find_tool(args.cuda_bin, "cuobjdump")

    out_dir = tempfile.mkdtemp(prefix="lop3-lut-")
    ok = True
    print(f"{'function':22s} {'LUT':>5}  {'printed sources':20s}  verdict")
    for index, (name, body, want) in enumerate(CASES):
        ptx = os.path.join(out_dir, f"case{index}.ptx")
        cubin = os.path.join(out_dir, f"case{index}.cubin")
        with open(ptx, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(PTX_HEAD.format(body="    " + body))
        run([ptxas, "-arch=sm_120", "-o", cubin, ptx])
        sass = run([cuobjdump, "-sass", cubin])
        lines = RE_LOP3.findall(sass)
        expected = [want(a, b, c) for a, b, c in
                    ((i >> 2 & 1, i >> 1 & 1, i & 1) for i in range(8))]
        if len(lines) != 1:
            print(f"{name:22s}  -     {'-':20s}  cannot verify ({len(lines)} LOP3)")
            continue
        fields = [f.strip().replace(".reuse", "") for f in lines[0].split(",")]
        sources = fields[1:4]
        lut = int(next(f for f in fields if f.startswith("0x")), 16)
        known = register_values(sass)
        got = evaluate(lut, sources, known)
        if got is None:
            print(f"{name:22s} 0x{lut:02x}  {', '.join(sources):20s}  "
                  "cannot verify (source not a parameter)")
            continue
        verdict = "OK" if got == expected else "MISMATCH"
        ok &= got == expected
        print(f"{name:22s} 0x{lut:02x}  {', '.join(sources):20s}  [{verdict}]")
    if args.keep:
        print(f"\nkept: {out_dir}")
    else:
        shutil.rmtree(out_dir, ignore_errors=True)
    print("\nconvention: bit i = ((i&4)? first : 0, (i&2)? second : 0, (i&1)? third : 0)"
          if ok else "\nFAILED: the toolchain disagrees with the documented convention")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
