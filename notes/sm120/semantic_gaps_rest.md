# sm_120 non-graphics, non-compute instructions — semantic gaps

<!-- notes-status -->
**Status:** active  
**Evidence:** mixed  
**Tier confidence:** medium  
**Last verified:** 2026-10  
**Probe:** none in this note — it indexes gaps recorded in the per-instruction notes  
**Open items:** 5 open item(s)  
**Audit:** `tools/notes_audit.py` · basis: synthesis of the sm_90-side instruction notes, the rendered sm_120 notes and their `## Open questions` blocks

## Conclusion

This is the companion of [`semantic_gaps.md`](semantic_gaps.md) (which covers the *pure
compute* set).  It accounts for the **rest of the sm_120 instruction set**: the 95
instructions that are neither graphics nor side-effect-free compute — memory access, TMA /
bulk copy, synchronisation and ordering, control flow, architectural state, scheduling, warp
bookkeeping and PC/work-id.

Counting boundary, so the two registers add up:

| bucket | count | derivation |
|---|---:|---|
| mnemonics in the sm_120 dump | **259** | `sm120.json` |
| graphics / out of scope | **29** | 28 texture, surface, interpolation and TTU mnemonics plus `VOTE_VTG` |
| pure compute | **135** | 122 compute-pipe + 11 MIO-pipe + `LEPC`/`ULEPC`; **133** of these are registered in [`semantic_gaps.md`](semantic_gaps.md), whose Tier-A/B rows the 2026-10/11 RTX 5090 rounds closed (A 25 → 1, B 60 → 0), the other two are counted here as PC/work-id |
| **this register** | **95** | 259 − 29 − 135 |

State of the evidence for those 95: **72** have a note whose status block records sm_120
silicon evidence, **6** have no note anywhere, **12** still carry `Evidence: spec`, and the
notes' `## Open questions` blocks hold **141** open items in total.

Three tiers again: **A = 29** genuinely unclear, **B = 58** defined but a functional aspect
never verified, **C = 8** open only in their toolchain text form.

## Scope and method

In scope: every sm_120 mnemonic that is **not** in the graphics set
(`TEX TLD TLD4 TLDS TXD TXQ TXA TEXS TMML SULD SUST SUATOM SURED SUQUERY SUCCTL FOOTPRINT
VILD PIXLD ALD AST AL2P IPA ISBERD ISBEWR OUT STP CSMTEST TTU* VOTE_VTG`) and **not** in the
pure-compute set of [`semantic_gaps.md`](semantic_gaps.md).

A row enters **A** when one of the `semantic_gaps.md` criteria holds for a *functional* fact:
the dump does not define the behaviour, two readings fit, or the note states that the
function (not only its timing) is unknown.  It enters **B** when the definition is
unambiguous but no sm_120 result covers that aspect, and **C** when only the printed form or a
spelling alias is unconfirmed.

The hard numbers are mechanically recoverable — family membership from `sm120.json` pipes,
the evidence tier from each note's status block, the open-item count from its
`## Open questions` block — while the A/B/C judgement is curated from the open-item text.
Every row below is sourced from a note; the note remains authoritative for the wording.

## Family statistics

| family | n | sm_120-measured note | no note at all | note still `spec` | open items |
|---|---:|---:|---:|---:|---:|
| memory access | 23 | 16 | **4** (`LDGDEPBAR LDGMC REDG REDS`) | 2 (`LDCU LDTRAM`) | **33** |
| TMA / bulk copy | 9 | **9 / 9** | 0 | 0 | 19 |
| sync / ordering / divergence | 22 | 15 | 1 (`ACQSHMINIT`, only an sm100 note) | 5 (`UCGABARARV UCGABARGET UCGABARSET UCGABARWAIT UCGABAR_WAIT`) | **36** |
| control flow / lifecycle | 13 | 12 | 1 (`RTT`) | 0 | 16 |
| architectural state / modes | 18 | 11 | 1 (`CCTLT`) | 4 (`CS2UR UMEMSETS USETMAXREG UVIRTCOUNT`) | 27 |
| scheduling | 3 | 3 | 0 | 0 | 3 |
| warp bookkeeping | 4 | 4 | 0 | 0 | 4 |
| PC / work-id | 3 | 2 | 0 | 1 (`UGETNEXTWORKID`) | 3 |
| **total** | **95** | **72** | **6** | **12** | **141** |

## Tier A — semantics genuinely unclear (29)

| instruction | family | what is unclear | recorded in |
|---|---|---|---|
| `LDGDEPBAR` | memory | no note anywhere: the LDG group-count / wait semantics are undocumented | — |
| `LDGMC` | memory | no note anywhere: multicast-load target and combining semantics | — |
| `REDG` | memory | no note anywhere: global reduction scope, format and result semantics | — |
| `REDS` | memory | no note anywhere: shared reduction semantics | — |
| `STAS` | memory | the `[Ra.64]` split into {remote-shared address, mbarrier handle} is inferred | [`../sm90/instr/stas.md`](../sm90/instr/stas.md) |
| `REDAS` | memory | same split, plus `.SYS` scope, `PRIVATE`, and which `red.async` float types map here | [`../sm90/instr/redas.md`](../sm90/instr/redas.md) |
| `STSM` | memory | `MT88` transposed layout → HMMA operand mapping; why only 16-bit elements | [`../sm90/instr/stsm.md`](../sm90/instr/stsm.md) |
| `UTMAPF` | TMA | `.L2::cache_hint` — new field or reused one; `gather4`/`im2col` mode field semantics | [`../sm90/instr/utmapf.md`](../sm90/instr/utmapf.md) |
| `ACQSHMINIT` | sync | only an sm100 note: shared-memory initialise+acquire scope and semantics | [`../sm100/instr/acqshminit.md`](../sm100/instr/acqshminit.md) |
| `ACQBULK` | sync | the acquire scope (grid vs cluster) is not stated by the dump | [`../sm90/instr/acqbulk.md`](../sm90/instr/acqbulk.md) |
| `BAR` | sync | `.DEFER_BLOCKING` micro-semantics; whether every mode requires full-warp convergence | [`../sm90/instr/bar.md`](../sm90/instr/bar.md) |
| `DEPBAR` | sync | width and semantics of the async-copy counter behind `SB0` | [`../sm90/instr/depbar.md`](../sm90/instr/depbar.md) |
| `SYNCS` | sync | `.CCTL.WB/IVALL/WBALL`, `.WATCH`, and the bit-42 lock/poison meaning | [`../sm90/instr/syncs.md`](../sm90/instr/syncs.md) |
| `WARPSYNC` | sync | runtime meaning of `.EXCLUSIVE` (never emitted) | [`../sm90/instr/warpsync.md`](../sm90/instr/warpsync.md) |
| `UCGABAR_GET` | sync | `CGABARRIER` token layout is not spec-exposed; even the nvdisasm rendering is unknown | [`../sm90/instr/ucgabar_get.md`](../sm90/instr/ucgabar_get.md) |
| `UCGABAR_SET` | sync | same for the written value / initialisation semantics | [`../sm90/instr/ucgabar_set.md`](../sm90/instr/ucgabar_set.md) |
| `RTT` | control | no note anywhere: return-from-trap semantics | — |
| `EXIT` | control | `.KEEPREFCOUNT` vs `.PREEMPTED` runtime difference, and which refcount is kept | [`instr/exit.md`](instr/exit.md) |
| `BRXU` | control | runtime target formula (anchor-relative vs absolute) cannot be pinned statically | [`../sm90/instr/brxu.md`](../sm90/instr/brxu.md) |
| `JMXU` | control | same for the uniform indirect jump | [`../sm90/instr/jmxu.md`](../sm90/instr/jmxu.md) |
| `PREEXIT` | control | whether it touches `ATEXIT_PC`/`MATEXIT` beyond the PDL signal | [`../sm90/instr/preexit.md`](../sm90/instr/preexit.md) |
| `CCTLT` | state | no note anywhere: which cache/texture COPs exist and what they act on | — |
| `QSPC` | state | meaning of the `D` space; sm_120 window geometry mapped on one part only; `LDCU`-reads-0 quirk | [`../sm90/instr/qspc.md`](../sm90/instr/qspc.md) |
| `B2R` | state | `.WARP` state save/restore semantics, and which driver/trap path emits it | [`../sm90/instr/b2r.md`](../sm90/instr/b2r.md) |
| `PMTRIG` | state | how the host programs a tag-matching event; what arms `SR_SNAP_PM*` | [`../sm90/instr/pmtrig.md`](../sm90/instr/pmtrig.md) |
| `USETSHMSZ` | state | the hardware contract when CTA warps disagree | [`instr/usetshmsz.md`](instr/usetshmsz.md) |
| `NANOSLEEP` | scheduling | `.WARP`/`.SYNCS` meaning, duration rounding/cap, `.CLEAR` | [`../sm90/instr/nanosleep.md`](../sm90/instr/nanosleep.md) |
| `ELECT` | bookkeeping | whether `URd` is strictly the leader lane-id or an encoded token | [`../sm90/instr/elect.md`](../sm90/instr/elect.md) |
| `UGETNEXTWORKID` | PC / work-id | work-handle format (only an sm100-side empirical reading exists) | [`instr/ugetnextworkid.md`](instr/ugetnextworkid.md) |

## Tier B — defined, but a functional aspect is unverified (58)

- **memory (16)**: `ATOM ATOMG ATOMS LD LDC LDCU LDG LDGSTS LDL LDS LDSM LDTRAM ST STG STL
  STS` — plain `0x381`/`0x386` forms, `E=noe`, `.LTC64B/128B/256B` prefetch, `Pnz` always
  `PT`, `LDS`/`STS` `.X4/.X8/.X16` strides, `LDC` `.IL/.IS`, `LDCU` beyond the probed sizes,
  `LDTRAM` descriptor fields.
- **TMA / bulk (8)**: `UBLKCP UBLKPF UBLKRED UTMACCTL UTMACMDFLUSH UTMALDG UTMAREDG UTMASTG`
  — `sp2` cache hints, `SEQUENCED` ordering, `F32.FTZ.RN`, `_desc` forms, element type (it
  lives in the tensor map), commit-counter width.
- **sync (10)**: `ARRIVES BREAK BSSY BSYNC CGAERRBAR ERRBAR FENCE MEMBAR UCGABAR_ARV
  UCGABAR_WAIT` — `.LEGACY barop`, `.TRANSCNT` vs `.ARVCNT`, non-`PT` predicates, the 4-bit
  `barReg`, which error class a barrier drains, proxy-fence direction, VC/ASYNC variants,
  `.SYNCALL`.
- **control (8)**: `BRA BRX CALL JMP JMX KILL NANOTRAP RET` — `.INC`/`.DEC`, `RTV` banks,
  `depth`, absolute/const/uniform CALL, `URa` RET.
- **state (10)**: `CCTL CCTLL CS2R CS2UR R2B S2R S2UR UMEMSETS USETMAXREG UVIRTCOUNT` — COP
  coverage, the `0x1d90` form, the S2R/S2UR trigger heuristic, `R2B` state write-back, no
  sm_120 measurement for `UMEMSETS`/`UVIRTCOUNT`, `USETMAXREG` documented at `spec` only.
- **scheduling (2)**: `NOP YIELD` — YIELD's scheduler-policy strength/duration.
- **bookkeeping (2)**: `BPT ENDCOLLECTIVE` — whether ENDCOLLECTIVE has any hardware effect
  beyond clearing the `MCOLLECTIVE` declaration.
- **PC (2)**: `LEPC ULEPC` — the `.REL` relocatable form.

## Tier C — only the toolchain text / spelling is open (8)

`UCGABARARV UCGABARGET UCGABARSET UCGABARWAIT` (same opcodes as the underscore spellings; only
the rendered name is unknown), `GETLMEMBASE SETLMEMBASE SETCTAID` (cuobjdump text form
unconfirmed), `BMOV` (no real disassembly vector).

## Observations

1. **Synchronisation and state are the weakest families** — 36 and 27 open items, 12 notes
   still at `spec`, and `ACQSHMINIT`/`CCTLT`/`RTT` have no same-architecture note at all.
   `UCGABAR_SET`/`GET` are not even rendered by the toolchain, so their decode is unknown.
2. **Memory carries the most open items (33)** and is the only family with instructions that
   have no note anywhere (`LDGDEPBAR LDGMC REDG REDS`) — there, even the basic semantics is
   unwritten.
3. **TMA is the most complete family**: 9/9 have RTX 5090 evidence and all 19 open items are
   functional detail (counter width, `_desc` forms, cache hints, element type) — none is
   "we do not know what it does".
4. Compared with the pure-compute set (33/133 ≈ 25% without a same-named note, but mostly
   "result never read back"), this remainder has 6/95 with no note at all — a different kind
   of hole: undocumented rather than unmeasured.  The pure-compute register's own tiers are
   now closed by the 2026-10/11 probe rounds (A 25 → 1, B 60 → 0), so **these 29 A rows are
   the bulk of the remaining semantic work on sm_120**.

## Probe priorities

1. `ACQSHMINIT` / `ACQBULK`: acquire scope and pairing (2-CTA cluster probe).
2. `LDGMC` / `LDGDEPBAR` / `REDG` / `REDS`: write the minimal semantics first, then measure.
3. `UCGABAR_SET` / `GET`: recover the token layout and the rendered spelling from a hand-built
   cubin (`nvdisasm` table lookup), then a 2-CTA cluster run.
4. `DEPBAR` / `UTMACMDFLUSH`: the width of the counters behind `SB0` and the commit
   scoreboard (needs a performance-counter or NCU pass).
5. `ELECT`'s leader token and `QSPC`'s `D` space: cheap directed probes that settle two
   long-standing decode questions.

## Open questions

- Is `ACQSHMINIT`'s scope cluster-wide or CTA-local, and must it be paired with `ACQBULK`?  <!-- open-question: open blocked-by "needs a 2-CTA cluster probe on sm_120" -->
- Do `LDGMC`/`LDGDEPBAR`/`REDG`/`REDS` appear in stock compiler output at all, or are they
  driver/trap-only instructions?  <!-- open-question: open blocked-by "needs a cuobjdump corpus survey over the committed cubins" -->
- Can the `UCGABAR_SET`/`GET` token layout be recovered without a renderer for the opcode?  <!-- open-question: open blocked-by "needs a hand-built cubin plus an nvdisasm opcode-table lookup" -->
- What is the exact width of the counters behind `DEPBAR`'s `SB0` and `UTMACMDFLUSH`'s commit
  scoreboard?  <!-- open-question: open blocked-by "needs a performance-counter / NCU pass" -->
- Should the out-of-scope split (`TTU*`, `VOTE_VTG`) survive once the viewer indexes all 259
  mnemonics?  <!-- open-question: open blocked-by "a scope decision for the graphics notes" -->
