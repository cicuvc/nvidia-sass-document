# sm_120 pure-compute semantics — what is still unclear

<!-- notes-status -->
**Status:** active  
**Evidence:** mixed  
**Tier confidence:** medium  
**Last verified:** 2026-10  
**Probe:** none in this note — it indexes gaps recorded in the instruction notes  
**Open items:** 5 open item(s)  
**Audit:** `tools/notes_audit.py` · basis: synthesis of the curated `instr_src` fragments and the sm_90-side open items

## Conclusion

This note is the register of **pure-compute** sm_120 instructions whose *functional semantics*
(the value computed, the flags produced, the lane/format mapping) is still not settled.  It
is deliberately narrower than "unmeasured": an instruction whose latency is unmeasured but
whose arithmetic has been verified does **not** appear here.

Scope: no memory access (LD/ST/LDC/LDCU/TMA/bulk-copy/local), no synchronisation
(BAR/BSYNC/WARPSYNC/DEPBAR/FENCE/ERRBAR/ARRIVES/ACQBULK/ACQSHMINIT/UCGABAR), no control flow
(BRA/JMP/BRX/JMX/CALL/RET/EXIT/KILL/BSSY/SSY/PBREAK/BREAK/RTT), no architectural-state
read/write (S2R/S2UR/CS2R/CS2UR/SETLMEMBASE/GETLMEMBASE/USETMAXREG/USETSHMSZ/UVIRTCOUNT/
UMEMSETS/CCTL/PMTRIG/LEPC) and no scheduling (NOP/YIELD/NANOSLEEP).

Population: **122** pure-compute mnemonics in [`instr/`](instr/) (the compute-pipe set minus
the excluded families) plus **11** pure-compute MIO-pipe mnemonics documented in the sm_90
tree (`BREV F2F F2I FCHK FLO FRND I2F MUFU POPC MATCH SHFL`) — **133** instructions.

Three tiers:

| tier | meaning | count |
|---|---|---:|
| **A** | semantics genuinely unclear — the dump does not define it, two readings fit, or silicon contradicts the encoding's names | **25** |
| **B** | semantics defined but never verified on sm_120 — no functional result was ever read back | **60** |
| **C** | measured and clear; only timing or operand-form coverage is missing | remainder |

Only tier **A** is a defect in the documentation; tier B is the probe queue.  Every row below
points at the instruction note that records the gap, and `tools/sm120_instr_check.py --gaps`
recomputes the coarse split (measured / inherited / no same-named note / no decoder / no test).

## Scope and method

A row enters tier **A** only when one of these holds:

1. the ISA dump does not state the behaviour (e.g. which operand slot supplies the value);
2. two consistent readings of the same bits fit the evidence (e.g. a LUT evaluated in printed
   vs. PTX operand order — the case that produced the 2026-10 `LOP3` correction);
3. silicon behaviour contradicts the encoding's enum names (errata: `.SAT` returning 1.0,
   `BVal`/`Bop` acting as passthrough/inversion).

It enters tier **B** when the definition is unambiguous but no sm_120 test reads a result,
and tier **C** when a functional check exists and only latency/throughput/form coverage is
open.  The gap text is not authored here: every entry is taken from the
`## Measured behaviour` bullets of [`instr_src/`](instr_src/README.md) (or the sm_90 note's
`## Open questions` for the MIO-pipe set), so the instruction note remains the authoritative
statement and this file stays a view over it.

## Tier A — semantics genuinely unclear (25)

| instruction | family / pipe | what is unclear | recorded in |
|---|---|---|---|
| `UI2IP` | uniform convert (mdp) | which of the three source slots `URa/URb/URc` supplies the value — the dump does not say and no test assigns them | [`instr/ui2ip.md`](instr/ui2ip.md) |
| `UPRMT` | uniform permute | what `idx = 1` (indexed permute) selects; the `URb`-control form | [`instr/uprmt.md`](instr/uprmt.md) |
| `UIMNMX` | uniform integer | min/max sense and the `UPu`/`UPv` predicate meanings (only a scalar-analogue model; no result read back) | [`instr/uimnmx.md`](instr/uimnmx.md) |
| `UVIMNMX` | uniform video | sense, `PT`/`!PT` polarity, per-lane packed compare, `.RELU`, immediate form | [`instr/uvimnmx.md`](instr/uvimnmx.md) |
| `UFSETP` | uniform compare | `fcomp`/`bop` matrix, NaN handling and predicate polarity — no `UFSETP` result has ever been read | [`instr/ufsetp.md`](instr/ufsetp.md) |
| `UPSETP` | uniform predicate logic | the `bop0`/`bop1` combinations (no result read) | [`instr/upsetp.md`](instr/upsetp.md) |
| `HSET2` | packed FP16 compare | `BVal`/`Bop` measured **against** their enum names: `BM` true = `0xffffffff`, `BF` true = `0x3c003c00`; `AND` = per-lane passthrough, `OR` = always true, `XOR` = per-lane NOT.  Third output `Pp` unverified | [`instr/hset2.md`](instr/hset2.md) |
| `HADD2` | packed FP16 add | `.SAT` returns **1.0** for positive overflow / 0.0 for negative instead of saturating; non-`.F32` packed-output encodings never verified | [`instr/hadd2.md`](instr/hadd2.md) |
| `HFMA2` | packed FP16 FMA | `.SAT` same 1.0/0.0 anomaly (reproduced from a hand-built class and from `__hfma2_sat`) | [`instr/hfma2.md`](instr/hfma2.md) |
| `HMUL2` | packed FP16 mul | `.SAT` same anomaly; `E8M7_V2`/`E6M9_V2` output formats unverified | [`instr/hmul2.md`](instr/hmul2.md) |
| `USEL` | uniform select | `.64` register false path returns `{URb,URb}` — `URb+1` is never read; the intended semantics is unknown | [`instr/usel.md`](instr/usel.md) |
| `P2R` | predicate → GPR | how condition codes beyond P0–P6 pack inside the byte (only `0x7f` was probed) | [`instr/p2r.md`](instr/p2r.md) |
| `R2P` | GPR → predicate | meaning/position of `.Bsel` beyond `B0` — reconstruction-level only | [`instr/r2p.md`](instr/r2p.md) |
| `LEA` | int_pipe | sm_120 HI formula differs from the dump/sm_90 note, and the exact `~Ra`/`Pp` contribution of the `.X` forms is not pinned | [`instr/lea.md`](instr/lea.md) |
| `IDE` | int_pipe | action bit [84] has no observable effect; `Sb` is locked to `0x0C10` (other values fault 715) — the field's design meaning is unknown | [`instr/ide.md`](instr/ide.md) |
| `MOVM` | int_pipe | which of the five `sz`/`mode` combinations execute, and why a 64-bit destination takes only a 32-bit source | [`instr/movm.md`](instr/movm.md) |
| `SHL` | int_pipe | whether the shift amount clamps at 32 (like the measured `SHF.*.U32`) or masks differently | [`instr/shl.md`](instr/shl.md) |
| `SHR` | int_pipe | whether the direction/half-select bits are really fixed | [`instr/shr.md`](instr/shr.md) |
| `FRND` | MIO / float round | `Round3` enum → IEEE 754 rounding-mode mapping unknown (open in the sm_90 note) | [`../../sm90/instr/frnd.md`](../sm90/instr/frnd.md) |
| `UFRND` | uniform round | inherits the same `ROUND` vs `FLOOR`/`CEIL`/`TRUNC` mapping gap; no rounded value read back | [`instr/ufrnd.md`](instr/ufrnd.md) |
| `UF2FP` | uniform packed convert | **partial-write semantics** — what the untouched half of `Rd` holds; 8-bit/tf32 formats unverified | [`instr/uf2fp.md`](instr/uf2fp.md) |
| `SHFL` | MIO / warp shuffle | meaning of `Pu` (source-lane-valid) and the 64-bit/vector split | [`../../sm90/instr/shfl.md`](../sm90/instr/shfl.md) |
| `MATCH` | MIO / warp collective | behaviour with a non-full membermask (whether a `WARPSYNC` is required first) | [`../../sm90/instr/match.md`](../sm90/instr/match.md) |
| `F2I` | MIO / convert | `F16`/`BF16` source lowering and semantics (ptxas never emitted it directly) | [`../../sm90/instr/f2i.md`](../sm90/instr/f2i.md) |
| `DSETP` | fma64lite | flag polarity of the 16 compare modes — `MIN`/`MAX` are still marked "always false?"/"always true?" in the sm_90 note | [`instr/dsetp.md`](instr/dsetp.md) |

## Tier B — defined but never verified on sm_120 (60)

Grouped by family; each family lists the mnemonics and the aspect that has no sm_120 result.
All of these live in [`instr/`](instr/) unless marked MIO.

| family | mnemonics | unverified aspect |
|---|---|---|
| uniform FP arithmetic | `UFADD UFFMA UFMUL UFMNMX UFHADD UFHFMA` | rounding, single-rounding fusion, `.SAT`, `.FMZ`/`.FTZ`, NaN/denormal — probes keep every result dead |
| uniform convert | `UF2F UF2I UF2IP UI2F UI2FP UI2I UIABS` | converted value, rounding modes, out-of-range/NaN, packing order |
| uniform select/compare | `UFSEL UFSET` | source polarity and format behaviour of the result |
| uniform integer/bit | `UIADD3.64 ULOP32I UPLOP3 ULEA ULOP USHL USHR UR2UP USGXT UISETP ULEPC` | 64-bit add function; folded lop+invert field; register-input variants; `.X`/`.SX32`/`.LO`; `UPu`/`pop`; shift values; what `UR2UP` writes; `Sb` immediate range; 64-bit compare edge cases; `.REL` |
| packed FP16 | `HADD2_32I HFMA2_32I HMUL2_32I FHADD FHFMA HSETP2` | three `_32I` forms have no measurement at all; scalar FP16 `.SAT`/`H1` extract/uniform-source; `HSETP2`'s remaining 10 compare conditions |
| FP32 / integer scalar | `FADD32I FFMA32I FMUL32I FSEL FSET FSETP FMNMX SEL MOV PRMT F2FP LOP32I ISCADD ISCADD32I IADD IADD32I` | `_32I` spellings have no bit-level arithmetic test; `FSEL` has no dedicated check at all; `.FTZ` existence; `_simple`/`Pv` alias; `_pred` forms; `_64_` select; 64-bit/uniform MOV shapes; PRMT const-bank + sustained chain; unprobed `F2FP` `dstfmt`/`srcfmt` (`E0M3 E2M3 E3M2 E3M4 E8 S2_6`, `_scale` MX families); `LOP32I`'s `Pu` path; `Pu` carry meaning; 64-bit `IADD`/`.X` |
| convert / pack | `I2FP I2IP F2IP I2I IMUL` | conversion value and halfway rounding; packing order/extract/ROUND-vs-TRUNC/saturation; non-`.SAT` truncation; IMUL's RZ-addend, `.U32`/`S32`, WIDE `Pu` |
| tensor | `IMMA HMMA QMMA MXQMMA OMMA DMMA` | no bit-exact IMMA check; sparse `Re` layout, indexed-RF descriptor, TF32/E6M9; F16 destination, sparse `sparseId`, row/col numerics; `MXQMMA` has no measurement at all; `OMMA`'s `E0M3`/`UE4M3` and `_sp_scale_`; `DMMA` has no measurement on any host |
| MIO / SFU | `MUFU` | fp16 variants, which operation selects the `F64Imm` form, and the `VarLatOperandEnc` mechanism |

## Tier C — measured and clear (timing / form coverage only)

`IADD3 IMAD IMNMX IABS BMSK SGXT LOP LOP3 SHF PLOP3 ISETP MOV32I MOV64IUR UIMAD UIADD3
UISETP UBMSK UBREV UPOPC USHF UMOV UP2UR ULEPC VOTE VOTEU REDUX FADD FMUL FFMA FMNMX FSET
FSETP FSWZADD IDP IDP4A HMNMX2 HSET2 HADD2 HMUL2 DADD DMUL DFMA CLMAD` plus the MIO-pipe
`F2F BREV FLO POPC FCHK I2F`.

Their open items are latency/throughput/admission or operand forms that no longer exist on
sm_120 (the const-bank `RRC`/`RRCx`/`RCR`/`RCxR` shapes are absent from the dump).  A measured
value here is a verified value: e.g. `FFMA` has a 160/160 bit-exact rounding model,
`CLMAD` is verified against the GF(2)[x] model, `FSWZADD`'s `div` field and per-quad signs
are measured.

## Probe priorities

1. **Read back the uniform FP stack** (`UFADD UFFMA UFMUL UFMNMX UF2F UF2I UF2IP UF2FP UFHADD
   UFHFMA UI2F UI2FP UI2I UIABS`) — one kernel can cover 14 mnemonics; today every one is
   throughput-only because the probes use dead UR destinations.
2. **Explain the packed-FP anomalies** (`HSET2`/`HSETP2` `BVal`/`Bop`, `HFMA2`/`HMUL2`/
   `HADD2` `.SAT`) with a modifier sweep, so the notes can state a rule instead of an
   observation.
3. **Pin the uniformly-undefined fields** (`UI2IP` source slot, `UPRMT` `idx=1`, `UIMNMX`/
   `UVIMNMX` predicates, `P2R` upper bits, `R2P` `.Bsel`) — the dump is silent, so only
   directed experiments help.
4. **Tensor minimal cases** (`MXQMMA`, `DMMA`) and an IMMA bit-exact reference model.
5. **`Round3` → IEEE mapping** for `FRND`/`UFRND` (12 enumerated cases settle it for both).

## Open questions

- Which of the tier-A anomalies are erratum-class (fixed in a later chip) versus
  intentionally undocumented behaviour?  <!-- open-question: open blocked-by "needs a second silicon generation (sm_100/sm_103) to compare against GB202" -->
- Is `USEL`'s `.64` register false path a masked-register-file effect or a decode bug?  <!-- open-question: open blocked-by "needs a probe that writes URb+1 and reads the pair" -->
- Does `UI2FP`'s missing `RM`/`RP` enum value mean the mode is illegal or silently aliased to
  `RN`?  <!-- open-question: open blocked-by "needs an illegal-encoding probe on sm_120" -->
- Do the `E0M3`/`E2M3`/`E3M2`/`E3M4`/`E8`/`S2_6` F2FP formats follow the same rounding model
  as the probed `E4M3`/`E5M2`, or are the MX8 scale forms structurally different?  <!-- open-question: open blocked-by "needs the MXFP8/MXFP4 reference model first" -->
- Should the MIO-pipe pure-compute set (`MUFU F2F F2I FRND I2F POPC BREV FLO FCHK MATCH
  SHFL`) move into `notes/sm120/instr/` so it is covered by the same rendering and gap
  reporting?  <!-- open-question: open blocked-by "a scope decision: the sm_120 note set is defined by compute pipes" -->

## History / retracted hypotheses

> Claims below were **superseded, refuted, or never settled** by later work; they are kept for
> provenance. Do not cite them as current.

- **Superseded (2026-10): `LOP3` LUT labels were read in PTX operand order.**  The index is the
  printed SASS order and ptxas swaps sources to reuse a table; recomputing the rows and probing
  ptxas corrected `0x0C`, `0xE0`, `0x55`, the mux rows, `0xE8` and `0x1A`
  ([`../sm90/instr/lop3.md`](../sm90/instr/lop3.md) § History,
  [`../../tools/probes/lut3_index_probe.py`](../../tools/probes/lut3_index_probe.py)).
- **Superseded (2026-10): bare `UIMAD` was documented as the HI variant.**  It is LO (`0x12a4`)
  in both directions of the toolchain
  ([`../sm90/instr/uimad.md`](../sm90/instr/uimad.md) § History,
  [`../../tools/probes/uimad_spelling_probe.py`](../../tools/probes/uimad_spelling_probe.py)).
