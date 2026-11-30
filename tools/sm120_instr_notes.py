#!/usr/bin/env python3
"""Render ``notes/sm120/instr/*.md`` with the silicon evidence that already exists.

Why this tool exists
--------------------
``tools/isa_coverage.py`` renders every architecture's per-instruction note from its ISA
dump, so the sm_120 notes say *what the encoding claims* and nothing else.  But most of
the measured behaviour of these instructions was collected on an RTX 5090 (GB202, sm_120)
and written down under ``notes/sm90/`` -- that tree documents the *sm_90* ISA, so the
sm_120-side note was the only place a reader could not find it.  This tool closes that
gap: it renders the same dump-derived note ``isa_coverage.py`` produces, and inserts the
collected evidence between the conclusion and the tables:

* ``## Semantics``                -- what the instruction computes (curated, from the
  ``notes/sm90/instr/<mnem>.md`` reference and the sm_120 arch notes)
* ``## Measured behaviour``       -- the silicon facts, each attributed to its host and
  its source note (curated)
* ``## sm_90 <-> sm_120``         -- the structural diff of the two dumps, computed
* ``## Where the evidence lives`` -- every note/tool/test in the repo that holds
  evidence for this mnemonic, with the source note's own status block
* ``## Measurement status``       -- replaces the generator's "Measurement (placeholder)"

Inputs
------
In-place curated sections inside ``notes/sm120/instr/<mnem>.md``:

    ## Semantics
    ...
    ## Measured behaviour
    ...

Those two sections are preserved verbatim when re-rendering the dump-derived tables and
computed evidence maps.  A mnemonic without them gets a placeholder (``--check`` reports
it, ``--strict`` fails on it).

Usage
-----
    python3 tools/sm120_instr_notes.py --list          # what would be rendered, and why
    python3 tools/sm120_instr_notes.py --mnem FADD     # print one note to stdout
    python3 tools/sm120_instr_notes.py --write         # write notes/sm120/instr/*.md
    python3 tools/sm120_instr_notes.py --check         # fail when a note is stale
    python3 tools/sm120_instr_notes.py --stats         # coverage of the curated fragments

Generated content is the same text ``isa_coverage.py`` renders; the four hand-written
notes that predate the generator (``getlmembase``, ``setlmembase``, ``uclea``, ``yield``)
are never touched.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import isa_coverage as ic          # noqa: E402
import isa_diff_sm90_sm120 as diff  # noqa: E402
import notes_audit as na           # noqa: E402

REPO = ic.REPO
NOTES = ic.NOTES_DIR
ARCH = "sm120"
INSTR_DIR = os.path.join(NOTES, ARCH, "instr")

#: Notes in ``notes/sm120/instr/`` that were written by hand before the generator existed
#: and are not owned by it (nor by this tool).  ``uclea`` is the relocated sm120-side
#: authority for the sm_90 UCLEA note, so it must stay hand-maintained.
HANDWRITTEN = {"getlmembase", "setlmembase", "uclea", "yield"}

#: Pure-compute / warp-compute mnemonics that execute on ``mio_pipe`` (SFU / XU / CBU-MIO)
#: rather than ``ic.COMPUTE_PIPES``, so ``isa_coverage.py`` omits them by default.
MIO_COMPUTE_EXTRA = (
    "BREV", "F2F", "F2I", "FCHK", "FLO", "FRND", "I2F",
    "MATCH", "MUFU", "POPC", "SHFL",
)

#: Non-compute mnemonics that still have an sm_120 note and a real sm_90-side reference:
#: control-flow / local / system instructions that the compute effort deliberately leaves
#: to other notes, but whose sm120 note is just as thin.  Graphics, texture, surface and
#: data-mover mnemonics stay out of scope.
NON_COMPUTE_EXTRA = ("EXIT", "KILL", "S2R", "LDTRAM")

BEGIN = ic.BEGIN
END = ic.END

#: Per-pipe measurement notes.  ``MNEMONIC``-specific numbers are in the curated fragment;
#: these are the pipe-level notes every instruction on that pipe can be cross-checked
#: against.
PIPE_EVIDENCE: dict[str, list[tuple[str, str]]] = {
    "int_pipe": [
        ("alulite_latency.md", "ALU-Lite GPR/predicate latency and bypass boundaries"),
        ("aluheavy_latency.md", "ALU-Heavy latency matrix and cross-leaf bypasses"),
        ("fixed_pipeline_issue_to_use_zh.md",
         "continuous-chain issue-to-use cycles for the fixed pipelines"),
    ],
    "fmalighter_pipe": [
        ("fmalite_latency.md", "FMA-Lite latency matrix (universal t+2 FP32 bypass)"),
    ],
    "fma64lite_pipe": [
        ("fp64_redirect_latency.md", "FP64/CLMAD redirected completion and visibility"),
    ],
    "fma64heavy_pipe": [
        ("fp64_redirect_latency.md", "FP64/CLMAD redirected completion and visibility"),
    ],
    "fp16_pipe": [
        ("fp16_latency.md", "coupled packed-FP latency (t+2 broadcast, F32 crossing)"),
    ],
    "udp_pipe": [
        ("udp_urf_topology.md", "uniform datapath: one fixed scalar UDP instruction/clock"),
    ],
    "fe_pipe": [
        ("fixed_admission_depth.md", "fixed scalar admission depths and the mixed-leaf matrix"),
    ],
}

#: Tools that are reference models for a whole instruction family rather than a decoder.
MODEL_TOOLS = {"hmma_model.py"}

#: Notes that are registries/ledgers rather than evidence about one instruction.
MENTION_EXCLUDE = {
    "sm120/index.md",
    "sm120/MEASUREMENTS.md",
    "sm120/measurements_index.md",
    "sm120/instr_verification_backlog.md",
    "sm120/semantic_gaps.md",
    "sm120/silver-status.md",
    "sm90/SM120_EVIDENCE.md",
    "AUDIT_BASELINE.md",
    "OPEN_QUESTIONS.md",
}

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.]{1,15}")
FRAGMENT_SECTIONS = ("## Semantics", "## Measured behaviour")


# ---------------------------------------------------------------------------
# Facts: dumps, notes, tools, tests
# ---------------------------------------------------------------------------

class Facts:
    """Everything this tool knows that is not the ISA dump itself (built once)."""

    def __init__(self) -> None:
        self.sm120 = ic.load_db(ARCH)
        self.sm90 = ic.load_db("sm90")
        self.table = ic.compute_mnemonics(ARCH)
        self.cross = {a: ic.compute_mnemonics(a) for a in ic.ARCHES if a != ARCH}
        self.by_mnem = diff.by_mnemonic(self.sm120["variants"])
        self.cmp = diff.compare(self.sm90, self.sm120)
        #: Only mnemonic-shaped tokens are counted while scanning; everything else in a
        #: file is irrelevant to the evidence map and would blow the index up.
        self.known = ({v["class"].split("__", 1)[0].upper() for v in self.sm120["variants"]}
                      | {(v.get("mnemonic") or "").upper() for v in self.sm90["variants"]}
                      | {(v.get("mnemonic") or "").upper() for v in self.sm120["variants"]}
                      | set(MIO_COMPUTE_EXTRA)
                      | set(NON_COMPUTE_EXTRA))
        self.sm90_facts = self._sm90_notes()
        self._scan_mentions()

    # -- sm_90 side ---------------------------------------------------------
    def _sm90_notes(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for name in os.listdir(os.path.join(NOTES, "sm90", "instr")):
            if not name.endswith(".md"):
                continue
            text = na.read(os.path.join(NOTES, "sm90", "instr", name))
            status = na.parse_status_block(text)
            sections = _measurement_sections(text, name[:-3].upper())
            out[name[:-3].upper()] = {
                "path": f"sm90/instr/{name}",
                "status": status,
                "sections": sections,
                "has_open_questions": "## Open questions" in text,
            }
        return out

    # -- mentions -----------------------------------------------------------
    def _scan_mentions(self) -> None:
        """``MNEMONIC`` -> {rel note/tool/test path: token count}."""
        counts: dict[str, dict[str, int]] = defaultdict(dict)
        for root, dirs, files in os.walk(NOTES):
            relroot = na.rel(root).replace(os.sep, "/")
            if relroot in (".", ""):
                relroot = ""
            if relroot.startswith("sm120/instr") or relroot.startswith("sm90/instr"):
                continue
            for name in files:
                if not name.endswith(".md"):
                    continue
                relpath = f"{relroot}/{name}" if relroot else name
                if relpath in MENTION_EXCLUDE or relpath.startswith(ARCH + "/instr"):
                    continue
                self._count(na.read(os.path.join(root, name)), relpath, counts)
        for sub in ("tools", "tests"):
            for root, _dirs, files in os.walk(os.path.join(REPO, sub)):
                if os.sep + "probes" in root:
                    continue
                for name in files:
                    if not name.endswith((".py", ".cu", ".sass")):
                        continue
                    path = os.path.join(root, name)
                    relpath = os.path.relpath(path, REPO).replace(os.sep, "/")
                    if os.path.getsize(path) > 400_000:
                        continue
                    self._count(_read_text(path), relpath, counts)
        self.mentions = counts

    def _count(self, text: str, relpath: str, counts: dict[str, dict[str, int]]) -> None:
        for token, number in Counter(TOKEN_RE.findall(text)).items():
            upper = token.upper()
            if upper not in self.known:
                continue
            counts[upper][relpath] = counts[upper].get(relpath, 0) + number

    # -- helpers ------------------------------------------------------------
    def variants(self, mnem: str) -> list[dict]:
        return self.by_mnem.get(mnem, [])

    def note_mentions(self, mnem: str) -> list[tuple[str, int]]:
        out = []
        for path, count in self.mentions.get(mnem, {}).items():
            if path.startswith("tools/") or path.startswith("tests/"):
                continue
            if path.startswith("sm90/instr/") or path.startswith("sm120/instr/"):
                continue
            out.append((path, count))
        return sorted(out, key=lambda item: (-item[1], item[0]))

    def decoders(self, mnem: str) -> list[str]:
        """Decoder tools that cover the mnemonic, ones named after it first."""
        paths = [path for path in self.mentions.get(mnem, {}) if path.startswith("tools/decode_")]
        return sorted(paths, key=lambda p: (mnem.lower() not in os.path.basename(p).lower(), p))

    def tools(self, mnem: str) -> list[str]:
        """Reference models/tools for the mnemonic (named after it, or a known model)."""
        named = [path for path in self.mentions.get(mnem, {})
                 if path.startswith("tools/") and not path.startswith("tools/decode_")
                 and (mnem.lower() in os.path.basename(path).lower()
                      or os.path.basename(path) in MODEL_TOOLS)]
        return sorted(named)

    def tests(self, mnem: str) -> list[str]:
        """Test/probe files that exercise the mnemonic, most specific first."""
        paths = [path for path in self.mentions.get(mnem, {}) if path.startswith("tests/")]
        return sorted(paths, key=lambda p: (mnem.lower() not in os.path.basename(p).lower(), p))


def _read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


MEASURE_WORDS = re.compile(
    r"(?i)\b(latenc|bypass|forward|throughput|boundar|stall|cycle|timing|admission|"
    r"issue.to.use|dependenc|bandwidth|conflict|contention|empirical|hazard|cost|"
    r"verified|measured|silicon|semantics|behaviou?r)\b")


def _measurement_sections(text: str, mnem: str) -> list[str]:
    """Section titles in a note that name measured behaviour in the title itself.

    Deliberately title-matched only: every section of an instruction note names the
    mnemonic, so a body match would list all of them and point at nothing.
    """
    out = []
    for line in text.splitlines():
        if not line.startswith("##"):
            continue
        title = line.lstrip("# ").strip()
        if MEASURE_WORDS.search(title):
            out.append(title)
        if len(out) >= 4:
            break
    return out


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _md_link(target: str, label: str | None = None) -> str:
    return f"[`{label or target}`]({target})"


def _note_link(path: str, label: str | None = None) -> str:
    """Link from a note under ``notes/sm120/instr/`` to ``path`` (repo- or notes-relative)."""
    base = os.path.join(NOTES, ARCH, "instr")
    target = os.path.join(REPO, path) if path.startswith(("tools/", "tests/")) \
        else os.path.join(NOTES, path)
    rel = os.path.relpath(target, base).replace(os.sep, "/")
    return _md_link(rel, label or path)


def render_semantics_block(fragment: str | None, mnem: str) -> str:
    if fragment is None:
        return (
            "## Semantics\n\n"
            f"The semantics of `{mnem}` are **not curated for this note yet**: the tables\n"
            "below are the ISA dump's own description of the encoding.  Follow the links\n"
            "under *Where the evidence lives* for what the instruction computes.\n"
        )
    return fragment.rstrip() + "\n"


def render_diff(facts: Facts, mnem: str) -> str:
    body = []
    changed = facts.cmp["changed"].get(mnem)
    in_sm90 = mnem in facts.sm90_facts
    dump90 = [v for v in facts.sm90["variants"]
              if (v.get("mnemonic") or "").upper() == mnem]
    if not dump90:
        body.append(f"`{mnem}` has **no counterpart in the sm_90 dump** — it is a "
                    "Blackwell-only instruction.  Its operand shapes and encodings exist "
                    "only in the sm_120 description above; no sm_90 note can confirm its "
                    "behaviour by analogy.")
    else:
        body.append(f"Present in both dumps: **{len(dump90)}** sm_90 CLASS variant(s) vs "
                    f"**{len(facts.variants(mnem))}** sm_120 CLASS variant(s).")
        if changed:
            if changed["shapes_only_sm120"]:
                body.append("Operand shapes added on sm_120: "
                            + ", ".join(f"`{s}`" for s in changed["shapes_only_sm120"]) + ".")
            if changed["shapes_only_sm90"]:
                body.append("sm_90-only operand shapes (absent on sm_120): "
                            + ", ".join(f"`{s}`" for s in changed["shapes_only_sm90"]) + ".")
            if changed["opcodes_only_sm120"]:
                body.append("Encodings/opcodes added on sm_120: "
                            + ", ".join(f"`{o}`" for o in changed["opcodes_only_sm120"]) + ".")
            if changed["opcodes_only_sm90"]:
                body.append("sm_90-only encodings: "
                            + ", ".join(f"`{o}`" for o in changed["opcodes_only_sm90"]) + ".")
        else:
            body.append("Operand shapes and opcodes are **identical** in the two dumps, so "
                        "the sm_90-side encoding discussion applies unchanged; only the "
                        "behaviour notes below are sm_120-specific.")
    if in_sm90 and not dump90:
        body.append("(`notes/sm90/instr` documents this mnemonic even though the sm_90 dump "
                    "does not carry it under that name — check the linked note.)")
    return "## sm_90 ↔ sm_120\n\n" + "\n\n".join(body) + "\n"


def render_evidence(facts: Facts, mnem: str, info: dict) -> str:
    rows = []
    source = facts.sm90_facts.get(mnem)
    if source:
        status = source["status"]
        bits = []
        for field in ("Evidence", "Tier confidence", "Last verified"):
            if status.get(field):
                bits.append(f"{field} `{status[field]}`")
        what = "the mnemonic's authoritative measured-behaviour note"
        if source["sections"]:
            what += "; sections: " + ", ".join(f"§ {t}" for t in source["sections"])
        if bits:
            what += " — " + ", ".join(bits)
        rows.append(("sm_90-side reference", source["path"], what))
    for pipe in info["pipes"]:
        for name, what in PIPE_EVIDENCE.get(pipe, []):
            rows.append(("pipe evidence", f"{ARCH}/{name}", what))
    for path, count in facts.note_mentions(mnem)[:3]:
        rows.append(("architecture note", path, f"mentions `{mnem}` {count}×"))
    for path in facts.decoders(mnem)[:3]:
        rows.append(("decoder", path, "bit-exact decode against real encodings"))
    for path in facts.tools(mnem)[:2]:
        rows.append(("model / tooling", path, "reference model or solver for the instruction"))
    for path in facts.tests(mnem)[:4]:
        rows.append(("test / probe", path, "exercises the instruction (presence only)"))
    rows.append(("measurement registry", f"{ARCH}/measurements_index.md",
                 "machine index of every sm_120 measurement and the note holding it"))

    out = ["## Where the evidence lives", "",
           "| kind | source | what it holds |", "|---|---|---|"]
    seen = set()
    for kind, path, what in rows:
        key = (kind, path, what)
        if key in seen:
            continue
        seen.add(key)
        label = path.split("/", 1)[1] if path.startswith(f"{ARCH}/") else path
        out.append(f"| {kind} | {_note_link(path, label)} | {what} |")
    return "\n".join(out) + "\n"


def render_measurement_status(facts: Facts, mnem: str) -> str:
    source = facts.sm90_facts.get(mnem)
    status = (source or {}).get("status") or {}
    evidence = status.get("Evidence") or ""
    probe = status.get("Probe") or ""
    head = "## Measurement status\n\n"
    probe_clean = re.sub(r"[`\s]+$", "", (probe or "").strip())
    if "sm120" in evidence:
        detail = f"`Evidence: {evidence}`"
        if probe_clean:
            detail += f", probe: `{probe_clean}`"
        text = (f"Measured on an sm_120 part.  The source note records the host and the probe "
                f"({detail}); the facts that matter for decoding are summarised under "
                f"*Measured behaviour* above, and the full record stays in that note.\n")
    elif source:
        text = (f"No probe of `{mnem}` on an sm_120 part is recorded for this note.  The "
                f"measured behaviour above is inherited from "
                f"{_note_link(source['path'], source['path'])}"
                f" (`Evidence: {evidence or 'unknown'}`), whose status block names the host "
                "that produced each number; nothing here upgrades this note's own tier.\n")
    else:
        text = (f"No note under this mnemonic records a silicon measurement of `{mnem}`.  The "
                "facts above come from the sources named in *Where the evidence lives* — "
                "the pipe-level sm_120 notes, a sibling instruction's note, or the probe that "
                "measured the surrounding behaviour — and each one states its host.  "
                "Everything else in this note is the ISA dump's claim, not silicon.\n")
    tail = (f"\nThe per-architecture queue is "
            f"{_md_link('../MEASUREMENTS.md', 'MEASUREMENTS.md')}; add a probe result here "
            "when one exists.\n")
    return head + text + tail


def insert_block(base: str, block: str) -> str:
    """Insert the collected-evidence block between the conclusion and the tables."""
    marker = base.index(BEGIN)
    return base[:marker] + block + "\n" + base[marker:]


def replace_measurement_section(base: str, replacement: str) -> str:
    start = base.index("## Measurement (placeholder)")
    end = base.index("\n## ", start + 1) + 1
    return base[:start] + replacement + base[end:]


def adjust_status(base: str, mnem: str) -> str:
    """Point the status block and the conclusion at the collected silicon evidence."""
    new = ("`sm120_instructions.txt` via `sm120.json`, re-rendered by "
           "`tools/sm120_instr_notes.py`; silicon claims are attributed to the note that "
           "measured them")
    base = re.sub(r"^\*\*Probe:\*\* .*$", f"**Probe:** {new}", base, count=1, flags=re.M)
    base = base.replace(
        "basis: generated by `tools/isa_coverage.py`",
        "basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus "
        "in-place curated Semantics / Measured behaviour")
    base = base.replace(
        "Hardware results go in *Measurement* (placeholder) and stay out of this\n"
        "section until they exist.",
        "Measured behaviour that exists in the repo is summarised under *Measured\n"
        "behaviour* with the note it came from; *Measurement status* says whether an sm_120\n"
        "probe of this mnemonic exists.")
    return base


def info_for(facts: Facts, mnem: str) -> dict:
    """The ``compute_mnemonics`` entry, synthesised for the NON_COMPUTE_EXTRA notes."""
    if mnem in facts.table:
        return facts.table[mnem]
    variants = facts.variants(mnem)
    pipes = ic.mnemonic_pipes(variants) if variants else set()
    return {
        "pipes": sorted(pipes & ic.COMPUTE_PIPES) or sorted(pipes),
        "all_pipes": sorted(pipes),
        "variants": len(variants),
        "instruction_types": sorted({(v.get("properties") or {}).get(
            "INSTRUCTION_TYPE", "?") for v in variants}),
    }


def render_note(facts: Facts, mnem: str, fragment: str | None) -> str:
    info = info_for(facts, mnem)
    base = ic.render_note(ARCH, mnem, facts.variants(mnem), info, facts.sm120, facts.cross)
    base = adjust_status(base, mnem)
    block = "\n".join((
        render_semantics_block(fragment, mnem),
        render_diff(facts, mnem),
        render_evidence(facts, mnem, info),
    ))
    base = insert_block(base, block)
    return replace_measurement_section(base, render_measurement_status(facts, mnem))


def validate_fragment(text: str, path: str) -> list[str]:
    problems = []
    for section in FRAGMENT_SECTIONS:
        if section not in text:
            problems.append(f"{path}: missing section {section!r}")
    headings = re.findall(r"(?m)^## .*$", text)
    extra = [h for h in headings if h not in FRAGMENT_SECTIONS]
    if extra:
        problems.append(f"{path}: unexpected heading(s) {extra} (only "
                        + ", ".join(FRAGMENT_SECTIONS) + " are allowed)")
    if not text.lstrip().startswith("## Semantics"):
        problems.append(f"{path}: must start with '## Semantics'")
    return problems


def load_fragment(mnem: str) -> str | None:
    """Extract the curated ``## Semantics`` + ``## Measured behaviour`` block in-place from ``instr/<mnem>.md``."""
    path = os.path.join(INSTR_DIR, f"{mnem.lower()}.md")
    if not os.path.exists(path):
        return None
    text = na.read(path)
    m = re.search(
        r"(?ms)^## Semantics\n.*?(?=^## sm_90 ↔ sm_120\n|^## Where the evidence lives\n|^<!-- generated:isa-notes:begin -->)",
        text,
    )
    if not m:
        return None
    block = m.group(0).rstrip() + "\n"
    if "not curated yet" in block and "## Measured behaviour" not in block:
        return None
    return block


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def target_mnemonics(facts: Facts) -> list[str]:
    names = set(facts.table) | set(MIO_COMPUTE_EXTRA) | set(NON_COMPUTE_EXTRA)
    names = {n for n in names if n.lower() not in HANDWRITTEN}
    missing = {n for n in names if not os.path.exists(os.path.join(INSTR_DIR, n.lower() + ".md"))
               and n not in facts.table and n not in MIO_COMPUTE_EXTRA}
    return sorted(names - missing)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="write the notes")
    ap.add_argument("--check", action="store_true", help="fail when a note is stale")
    ap.add_argument("--mnem", metavar="NAME", help="print one rendered note to stdout")
    ap.add_argument("--list", action="store_true", help="list the rendered mnemonics")
    ap.add_argument("--stats", action="store_true", help="fragment coverage per mnemonic")
    ap.add_argument("--dossier", nargs="+", metavar="MNEM",
                    help="print the computed evidence map for mnemonics (curation aid)")
    ap.add_argument("--strict", action="store_true",
                    help="with --check, also fail on mnemonics without a curated fragment")
    args = ap.parse_args(argv)

    facts = Facts()
    targets = target_mnemonics(facts)

    if args.dossier:
        for mnem in (name.upper() for name in args.dossier):
            if mnem not in targets:
                print(f"== {mnem}: not rendered by this tool")
                continue
            info = facts.table.get(mnem, {"pipes": [], "variants": 0,
                                          "instruction_types": []})
            print(f"== {mnem}  (pipes: {', '.join(info['pipes']) or '-'}; "
                  f"{len(facts.variants(mnem))} CLASS)")
            source = facts.sm90_facts.get(mnem)
            print("   sm90 note: " + (source["path"] if source else "- none -"))
            if source:
                print("      status: " + ", ".join(
                    f"{k}={v}" for k, v in source["status"].items()))
                print("      sections: " + ("; ".join(source["sections"]) or "-"))
            print("   sm120 note: " + os.path.join(INSTR_DIR, mnem.lower() + ".md"))
            for path, count in facts.note_mentions(mnem)[:5]:
                print(f"   related note: {path} ({count}x)")
            for path in facts.decoders(mnem)[:3]:
                print(f"   decoder: {path}")
            for path in facts.tests(mnem)[:5]:
                print(f"   test: {path}")
            changed = facts.cmp["changed"].get(mnem)
            if mnem not in facts.cmp["only_sm120"]:
                print("   dumps: present on sm90; "
                      + ("shapes/opcodes differ" if changed else "shapes/opcodes identical"))
            else:
                print("   dumps: sm120-only")
            print()
        return 0

    if args.mnem:
        mnem = args.mnem.upper()
        if mnem not in targets:
            raise SystemExit(f"{mnem} is not rendered by this tool (see --list)")
        sys.stdout.write(render_note(facts, mnem, load_fragment(mnem)))
        return 0

    missing = [n for n in targets if load_fragment(n) is None]
    if args.list:
        print(f"{len(targets)} note(s) rendered by {os.path.basename(__file__)}; "
              f"{len(targets) - len(missing)} curated, {len(missing)} without a fragment")
        for name in targets:
            mark = " " if name in missing else "f"
            print(f"  {mark} {name}")
        return 0

    if args.stats:
        print(f"rendered notes        : {len(targets)}")
        print(f"curated fragments     : {len(targets) - len(missing)}")
        print(f"without a fragment    : {len(missing)}")
        if missing:
            print("  " + " ".join(missing))
        return 0

    problems: list[str] = []
    for name in targets:
        fragment = load_fragment(name)
        if fragment is not None:
            problems.extend(validate_fragment(fragment, f"instr_src/{name.lower()}.md"))
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1

    written, stale = 0, []
    os.makedirs(INSTR_DIR, exist_ok=True)
    for name in targets:
        text = render_note(facts, name, load_fragment(name))
        path = os.path.join(INSTR_DIR, f"{name.lower()}.md")
        normal = lambda s: s.replace("\r\n", "\n")  # noqa: E731
        if args.check:
            if not os.path.exists(path) or normal(na.read(path)) != normal(text):
                stale.append(name)
            continue
        if args.write:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            written += 1

    if args.check:
        if missing and args.strict:
            stale.extend(f"{name}(no fragment)" for name in missing)
        if stale:
            print(f"CHECK FAILED: {len(stale)} stale/uncrated item(s): "
                  f"{', '.join(stale[:12])}{' …' if len(stale) > 12 else ''}", file=sys.stderr)
            return 1
        print(f"CHECK OK: {len(targets)} sm_120 instruction notes up to date "
              f"({len(targets) - len(missing)} curated)")
        return 0

    print(f"wrote {written} note(s) into notes/{ARCH}/instr/")
    if missing:
        print(f"  {len(missing)} mnemonic(s) still without a curated fragment: "
              + " ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
