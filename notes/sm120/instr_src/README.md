# `notes/sm120/instr_src/` — curated input for the sm_120 instruction notes

`tools/isa_coverage.py` renders `notes/sm120/instr/*.md` from the ISA dump alone, so those
notes describe the encoding and nothing else.  Everything the repo *measured* about the
same instruction mostly lives under `notes/sm90/` (that tree documents the sm_90 ISA, but
most of its silicon evidence was collected on an RTX 5090 — sm_120).  This directory holds
the missing half: one fragment per mnemonic, curated from the notes that actually contain
the evidence.

`tools/sm120_instr_notes.py` renders each note as

```
generated conclusion + status block
## Semantics                <- this fragment
## Measured behaviour        <- this fragment
## sm_90 ↔ sm_120            <- computed from the two dumps
## Where the evidence lives  <- computed from the repo
… the dump-derived tables (variants / properties / encoding / conditions) …
## Measurement status        <- computed from the linked note's status block
```

so the fragment is inserted verbatim: what is reviewed here is what the note says.

## Contract (enforced by `tools/sm120_instr_notes.py --check`)

* file name: `<mnemonic in lower case>.md` — `ffma.md`, `uiadd3.64.md`.
* exactly two sections, in this order, no others, no H1:

  ```markdown
  ## Semantics

  what the instruction computes, operand roles, modifiers, edge cases

  ## Measured behaviour

  - **<host>** — <fact> ([source note § section](relative link)).
  ```

* **links are written relative to `notes/sm120/instr/`** (that is where the note will
  live): `../../sm90/instr/ffma.md`, `../fmalite_latency.md`,
  `../../../tools/decode_ffma.py`, `../../../tests/asm_construct/test_ffma.py`.
* every measured claim names its host (`RTX 5090 / GB202` for sm_120 silicon, `H100`/`H20`
  for sm_90) and the note it comes from.  No host, no claim.
* numbers are copied exactly from the source; never rounded, never averaged, never
  invented.  When a source says "not measured", say that.
* when nothing is measured for the mnemonic, `## Measured behaviour` says so in one
  sentence and points at the pipe-level note (or omits the pointer if there is none) —
  an empty promise is worse than a short honest paragraph.
* no history/retraction prose here: retractions belong to the source note, and the
  fragment is a digest of its *current* conclusion.

`tools/sm120_instr_check.py` validates links and flags numbers that do not appear in the
sources named in the fragment.
