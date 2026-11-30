#!/usr/bin/env python3
"""Check the curated sm_120 instruction fragments and the notes rendered from them.

The fragments in ``notes/sm120/instr_src/`` are prose written by hand; the one thing that
must not go wrong is a *number* that no source contains, or a link that does not resolve.
This tool checks both, plus the note-level conventions the renderer is supposed to keep.

Checks performed
----------------
fragments
  * exactly the two sections ``## Semantics`` / ``## Measured behaviour``
  * every Markdown link resolves relative to ``notes/sm120/instr/`` (where the note lives)
  * every *quantitative* token (hex, decimal with a fraction or 3+ digits) appears in one
    of the local notes the fragment links -> a warning, because a number may legitimately
    be re-derived (a ratio, a sum) rather than quoted
  * a bullet that quotes a number names a host (RTX 5090 / GB202 / H100 / H20 / B200 …)

notes
  * every rendered note keeps its status block and its ``## Open questions`` section
  * every link in a rendered note resolves

Usage
-----
    python3 tools/sm120_instr_check.py                # fragments + notes
    python3 tools/sm120_instr_check.py --fragments    # fragments only
    python3 tools/sm120_instr_check.py --notes        # rendered notes only
    python3 tools/sm120_instr_check.py --strict       # warnings are failures too
"""

from __future__ import annotations

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import sm120_instr_notes as gen  # noqa: E402
import notes_audit as na         # noqa: E402

NOTE_DIR = gen.INSTR_DIR
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
QUANT_RE = re.compile(r"0x[0-9a-fA-F]+|\b\d+\.\d+\b|\b\d{3,}\b")
HOST_RE = re.compile(r"RTX 5090|GB202|GB20\d|H100|H20\b|H200|B200|B300|sm_?90|sm_?120")


def resolve(link: str) -> str | None:
    if "://" in link or link.startswith("#"):
        return None
    path = os.path.normpath(os.path.join(NOTE_DIR, link.split("#", 1)[0]))
    return path if os.path.exists(path) else ""


def check_fragment(mnem: str, path: str) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    text = na.read(path)
    relpath = f"instr_src/{os.path.basename(path)}"
    errors.extend(gen.validate_fragment(text, relpath))

    sources: list[str] = []
    for link in LINK_RE.findall(text):
        resolved = resolve(link)
        if resolved is None:
            continue
        if not resolved:
            errors.append(f"{relpath}: link does not resolve: {link}")
            continue
        sources.append(na.read(resolved))
    corpus = "\n".join(sources)
    # Hex digits are case-insensitive: a fragment may write 0x1E where cuobjdump prints 0x1e.
    corpus_folded = corpus.lower()
    for token in sorted(set(QUANT_RE.findall(text))):
        if token.lower() not in corpus_folded:
            warnings.append(f"{relpath}: {token!r} is not in any linked source")

    measured = text.split("## Measured behaviour", 1)[-1]
    for block in _bullet_blocks(measured):
        if QUANT_RE.search(block) and not HOST_RE.search(block):
            warnings.append(f"{relpath}: measured bullet names no host: "
                            f"{block.splitlines()[0][:80]}…")
    return errors, warnings


def _bullet_blocks(section: str) -> list[str]:
    """Bullet plus its indented continuation lines, one string per bullet."""
    blocks: list[list[str]] = []
    for line in section.splitlines():
        if line.startswith(("- ", "* ")):
            blocks.append([line])
        elif blocks and line.startswith((" ", "\t")) and line.strip():
            blocks[-1].append(line)
    return ["\n".join(block) for block in blocks]


def check_note(mnem: str, path: str) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    text = na.read(path)
    relpath = os.path.relpath(path, gen.NOTES).replace(os.sep, "/")
    if not na.parse_status_block(text):
        errors.append(f"{relpath}: no status block")
    if "## Open questions" not in text:
        errors.append(f"{relpath}: no '## Open questions' section")
    for section in ("## Semantics", "## Measured behaviour", "## Where the evidence lives",
                    "## Measurement status"):
        if section not in text:
            errors.append(f"{relpath}: missing {section!r}")
    for link in sorted(set(LINK_RE.findall(text))):
        if resolve(link) == "":
            errors.append(f"{relpath}: link does not resolve: {link}")
    return errors, []


def report_gaps(facts: "gen.Facts", targets: list[str]) -> int:
    """Where the collected evidence still has holes, per mnemonic and in summary."""
    measured, inherited, unmeasured, no_decoder, no_test = [], [], [], [], []
    for mnem in targets:
        source = facts.sm90_facts.get(mnem)
        evidence = ((source or {}).get("status") or {}).get("Evidence") or ""
        if source is None:
            unmeasured.append(mnem)
        elif "sm120" in evidence:
            measured.append(mnem)
        else:
            inherited.append(mnem)
        if not facts.decoders(mnem):
            no_decoder.append(mnem)
        if not facts.tests(mnem):
            no_test.append(mnem)
    print(f"mnemonics rendered            : {len(targets)}")
    print(f"measured on sm_120 (a note)   : {len(measured)}")
    print(f"inherited from another host   : {len(inherited)}")
    print(f"no instruction note anywhere  : {len(unmeasured)}")
    print(f"no decoder tool               : {len(no_decoder)}")
    print(f"no test/probe mentioning it   : {len(no_test)}")
    for title, names in (
        ("no sm_90-side note with this exact mnemonic (the fragment names the closest "
         "source instead — e.g. LDCU reads sm90/instr/uldc.md, QMMA reads "
         "sm90/arch/hmma_fda_model.md)", unmeasured),
        ("inherited from another host (an sm_120 probe of this mnemonic is missing)",
         inherited),
        ("no decoder tool", no_decoder),
        ("no test/probe mentioning it", no_test),
    ):
        print(f"\n## {title} ({len(names)})")
        print(" ".join(names))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fragments", action="store_true")
    ap.add_argument("--notes", action="store_true")
    ap.add_argument("--gaps", action="store_true",
                    help="report which mnemonics lack an sm_120 measurement / decoder / test")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--only", nargs="+", metavar="MNEM", help="restrict to these mnemonics")
    args = ap.parse_args(argv)
    do_fragments = args.fragments or not (args.notes or args.gaps)
    do_notes = args.notes or not (args.fragments or args.gaps)

    facts = gen.Facts()
    targets = gen.target_mnemonics(facts)
    if args.only:
        wanted = {name.upper() for name in args.only}
        targets = [name for name in targets if name in wanted]

    if args.gaps:
        return report_gaps(facts, targets)

    errors: list[str] = []
    warnings: list[str] = []
    for mnem in targets:
        if do_fragments:
            path = os.path.join(gen.SRC_DIR, f"{mnem.lower()}.md")
            if os.path.exists(path):
                err, warn = check_fragment(mnem, path)
                errors.extend(err)
                warnings.extend(warn)
        if do_notes:
            path = os.path.join(NOTE_DIR, f"{mnem.lower()}.md")
            if os.path.exists(path):
                err, warn = check_note(mnem, path)
                errors.extend(err)
                warnings.extend(warn)

    for warning in warnings:
        print(f"WARN  {warning}")
    for error in errors:
        print(f"ERROR {error}")
    print(f"checked {len(targets)} mnemonic(s): {len(errors)} error(s), "
          f"{len(warnings)} warning(s)")
    if errors or (warnings and args.strict):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
