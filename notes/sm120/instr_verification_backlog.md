# sm_120 instruction notes — verification backlog

<!-- notes-status -->
**Status:** active  
**Evidence:** mixed  
**Tier confidence:** medium  
**Last verified:** 2026-10  
**Probe:** no probe of this note; it tracks probes recorded elsewhere  
**Open items:** 5 work item(s) + 3 repo-level reconciliations  
**Audit:** `tools/notes_audit.py` · basis: the notes it tracks carry their own status blocks

## Conclusion

The 158 instruction notes under [`notes/sm120/instr/`](instr/) are no longer "dump only".  Each
one is rendered by [`tools/sm120_instr_notes.py`](../../tools/sm120_instr_notes.py) as:

| part | source |
|---|---|
| `## Semantics`, `## Measured behaviour` | curated in-place in [`instr/`](instr/) |
| `## sm_90 ↔ sm_120` | the two ISA dumps |
| `## Where the evidence lives` | the sm_90-side note (with its status block), the sm_120 pipe/latency/topology notes, decoders, models, probes and tests |
| `## Measurement status` | the linked note's own `Evidence:` tier |
| Variants / Properties / Encoding / Conditions / Pipe | `sm120.json` (the text `tools/isa_coverage.py` renders) |

Every fragment passed `tools/sm120_instr_check.py` before it was rendered, so all 158 notes
have both curated sections, every link resolves, and every quoted number appears in a source
the fragment names.  What is left is the *holes the fragments declare*, and those are the
work items below.  Measure them with:

```
python tools/sm120_instr_check.py --gaps       # per-evidence-class gaps, mnemonic lists
python tools/sm120_instr_check.py              # fragments + links + numbers + hosts
python tools/sm120_instr_notes.py --check --strict
```

Current split (`--gaps`): **91** mnemonics have an sm_120-measured sm_90-side note, **34**
inherit another host (an H100/H20/B200 measurement of the same instruction, no sm_120 run of
*that* mnemonic), and **33** have no note under that exact mnemonic — their fragments say so
and give the closest measured fact (for `LDCU`, `QMMA`/`MXQMMA`/`OMMA` and the uniform FP
stack the evidence is in a sibling note or a probe, not a same-named note).

The **functional-semantics** view of the same population — which pure-compute instructions are
genuinely unclear (25), merely unverified on sm_120 (60) or measured and clear — is
[`semantic_gaps.md`](semantic_gaps.md); the same register for the remaining non-graphics
instructions (memory / TMA / sync / control / state / scheduling, 95 instructions) is
[`semantic_gaps_rest.md`](semantic_gaps_rest.md).  This file tracks the work, those two track
the knowledge.

## V1 — decoder round-trip against real cuobjdump vectors

- [ ] **70 of 158** notes list a `tools/decode_*.py` in their evidence map; **88** do not
      (`--gaps` prints them).  The 109 existing decoders were validated against real
      cuobjdump vectors, so the gap is mnemonics whose only encoding evidence is the dump.
- [ ] Extend `tools/decode_*.py` to those 88; the decoder then appears in the note's evidence
      map automatically once the tool's source names the mnemonic.
- Blocked by: nothing — the recipe and worked examples are in `AGENTS.md`, and the field map
      per CLASS is in the note's own *Encoding* section.

## V2 — printed form versus the FORMAT-derived rendering

- [ ] The `operands` column of each note's *Variants* table is derived from `FORMAT`.  Confirm
      the exact cuobjdump spelling (modifier order, `.reuse` placement, `desc[UR]` composites)
      per variant.
- [ ] Start from the probes the evidence map lists: a mnemonic with a `test / probe` row
      already has a kernel that emits it; one without needs a kernel first (`--gaps` prints
      those 12).
- Blocked by: committed sm_120 cubins per mnemonic (the nvcc corpus under `tests/` is not
      committed, only the six fixture cubins).

## V3 — static latency tables

- [ ] `sm120_latencies.txt` gives pipe membership and the static true/output/anti tables.  The
      *measured* matrices are already digested into each note's *Measured behaviour* (the
      fragments cite `alulite_latency.md`, `aluheavy_latency.md`, `fmalite_latency.md`,
      `fmaheavy_latency.md`, `fp16_latency.md`, `fp64_redirect_latency.md`,
      `fixed_pipeline_issue_to_use_zh.md`), but the dump's own triples are still only in the
      dump.
- [ ] Where a fragment says "no mnemonic-specific measurement", its class may still have a
      pipe-level model — record the mnemonic against that model, or state that it is outside
      it (the uniform-datapath notes are explicit that their 1 op/clock sweep does **not**
      cover TMA, barrier or `S2UR`-class operations).
- Blocked by: nothing for transcription; a probe for the unmeasured pipes (`fma64heavy`,
      `fe_pipe` beyond admission depth).

## V4 — the probe queue (what an sm_120 run would buy)

Priority order, by evidence value:

1. **The uniform FP/convert stack** (`UFADD UFFMA UFMUL UFMNMX UFSEL UFSET UFSETP UFRND
   UF2F UF2I UF2IP UFHADD UFHFMA UI2F UI2I UI2IP UI2FP UIABS UIMNMX UVIADD UVIMNMX`).  The
   probes drive *dead* UR destinations, so rounding/NaN/denormal semantics and dependent
   latency are unverified for all of them; only throughput (`261 clocks / 256 ops`,
   `T(N) = N + 5`, 0.975 inst/clock at `yield=0`) is measured.
2. **The 34 inherited-from-another-host mnemonics** — the `*32I` immediate forms, `DFMA`,
   the packed-half `_32I` forms, `USH*`/`ULOP*`/`UPSETP`/`UR2UP`, and the CGA-barrier family.
   Each fragment names the host that produced the number it quotes; an sm_120 run would pin
   it to this architecture.
3. **`QMMA`/`MXQMMA`/`OMMA` arithmetic**: QMMA's srcFmt enum and the QMMA.SF block scaling
   were probed on the RTX 5090, MXQMMA has no functional measurement at all, and OMMA's
   bit-exact check covers one 32/32 case.
4. Worth a re-read when touched: `REDUX` has no latency/cadence probe, `VOTE`/`VOTEU` have no
   timing probe, and `HSET2`/`HSETP2`/`HMNMX2` are statically `fp16_pipe` but **measured on
   ALU Heavy** — a probe that trusts the static pipe will draw the wrong conclusion.

## V5 — mnemonic-diff follow-up

- [ ] `tools/isa_diff_sm90_sm120.py` reports **41 sm_120-only**, **20 sm_90-only** and **96**
      structurally changed mnemonics.  The compute subset is documented; the rest (`TTU*`,
      surface/graphics, `REDS`, `ACQSHMINIT`, the sm_90-only
      `BGMMA/BMMA/GATHER/SCATTER/HGMMA/IGMMA/QGMMA/...`) is deliberately out of scope.
- [ ] Decide explicitly for each remaining mnemonic whether it is out of scope
      (texture/surface/data-mover) or a gap.
- Blocked by: a scope decision, not by hardware.

## Repo-level reconciliations found while curating

- [x] **`notes/sm90/instr/uiadd3.md`** claimed "No `UIADD3.64` variant exists in the
      sm_90/sm_120 spec" while its own operand table listed `0x1297`/`0x1897`.  Fixed in
      2026-10; the note now states the 64-bit forms exist and records the old wording under
      its `## History` section.
- [x] **Bare `UIMAD` spelling**: `notes/sm90/instr/uimad.md` claimed plain `UIMAD` == `.HI`
      while `tests/asm_construct/test_uimad.py`'s header said plain == `.LO`.  Settled
      2026-10 in favour of **LO**: the assembler encodes bare and `.LO` to the same word
      `0x12a4`, and cuobjdump/nvdisasm print `0x12a4` bare and `0x12a6` as `UIMAD.HI`
      (reproducer: [`tools/probes/uimad_spelling_probe.py`](../../tools/probes/uimad_spelling_probe.py)).
      The note now states the LO reading and records the old claim under its `History`
      section; the sm_120 fragment states the same.
- [x] **`LOP3` LUT labels**: `notes/sm90/instr/lop3.md` labelled several 8-bit truth tables
      with the PTX operand order instead of the printed SASS order.  Recomputing every row
      from the documented bit convention and checking the discriminating ones against ptxas
      13.4 (sm_120) corrected `0x0C` (`~A & B`, not `A & ~B`), `0xE0` (`A & (B|C)`), `0x55`
      (`~C`), the mux rows (`0xB8`/`0xCA`/`0xE2`), `0xE8` (majority) and `0x1A`; the note now
      says plainly that ptxas swaps the sources to reuse a table
      (reproducer: [`tools/probes/lut3_index_probe.py`](../../tools/probes/lut3_index_probe.py)).
      `tests/asm_construct/test_lop3.py`'s case names now match the model they are compared
      against (comments only, no expectation changed).
- [ ] **`LEA.HI` formula**: `notes/sm90/instr/lea.md`'s variant overview stated the dump
      formula while its § Verified semantics records a *different* measured formula on sm_120.
      2026-10 added cross-references in both directions, but which one the sm_90 part
      implements is still unverified (needs an H100/H20 run of the same 27-case battery).


## What a tier upgrade requires

A rendered note may leave `Evidence: spec` only when an sm_120 measurement of **that**
mnemonic exists and is linked from its *Measurement status* section.  Editing the tier without
one is the single change this structure exists to prevent: the *Measurement status* sentence is
generated from the linked note's status block, so an upgrade always names where the number came
from.  The per-architecture queue of mnemonics without a measurement remains
[`MEASUREMENTS.md`](MEASUREMENTS.md).
