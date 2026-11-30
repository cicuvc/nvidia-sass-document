# sm_120 pure-compute semantics — what is still unclear

<!-- notes-status -->
**Status:** active  
**Evidence:** mixed  
**Tier confidence:** medium  
**Last verified:** 2026-10  
**Probe:** none in this note — it indexes gaps recorded in the instruction notes  
**Open items:** 5 open item(s)  
**Audit:** `tools/notes_audit.py` · basis: synthesis of the curated `instr/` notes and the sm_90-side open items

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
the excluded families) plus **11** pure-compute MIO-pipe mnemonics, now also documented in
[`instr/`](instr/) (`BREV F2F F2I FCHK FLO FRND I2F MUFU POPC MATCH SHFL`) — **133**
instructions.  The 2026-10/11 probe rounds silicon-verified the Tier-A and Tier-B rows
(A 25 → **1**, B 60 → **0**); the remaining non-graphics instructions (memory access, TMA,
synchronisation, control flow, architectural state, scheduling) have their own register:
[`semantic_gaps_rest.md`](semantic_gaps_rest.md).

Three tiers:

| tier | meaning | count |
|---|---|---:|
| **A** | semantics genuinely unclear — the dump does not define it, two readings fit, or silicon contradicts the encoding's names | **1** |
| **B** | semantics defined but never verified on sm_120 — no functional result was ever read back | **0** |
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
`## Measured behaviour` bullets of [`instr/`](instr/) (or the sm_90 note's
`## Open questions` for the MIO-pipe set), so the instruction note remains the authoritative
statement and this file stays a view over it.

## Tier A — semantics genuinely unclear (1)

| instruction | family / pipe | what is unclear | recorded in |
|---|---|---|---|
| `IDE` | int_pipe | action bit [84] has no observable effect; `Sb` is locked to `0x0C10` (other values fault 715) — the field's internal design meaning is unknown | [`instr/ide.md`](instr/ide.md) |

## Tier B — defined but never verified on sm_120 (0)

All 60 original Tier-B mnemonics now have RTX 5090 (GB202, sm_120) functional readback
verification ([`../../tests/asm_construct/test_tier_b_sm120.py`](../../tests/asm_construct/test_tier_b_sm120.py))
and have moved to Tier C below.

## Tier C — measured and clear (timing / form coverage only)

`IADD3 IADD IADD32I ISCADD ISCADD32I IMAD IMUL IMNMX IABS BMSK SGXT LOP LOP3 LOP32I SHF SHL SHR
LEA MOVM P2R R2P PLOP3 ISETP SEL MOV MOV32I MOV64IUR PRMT F2FP UIMAD UIADD3 UIADD3.64 UISETP
UBMSK UBREV UPOPC USHF USHL USHR USGXT UMOV UP2UR UR2UP ULEPC ULEA ULOP ULOP32I UPLOP3 UI2IP
UI2I UI2F UI2FP UIABS UPRMT UIMNMX UVIMNMX UFADD UFFMA UFMUL UFMNMX UFHADD UFHFMA UFSEL UFSET
UFSETP UPSETP USEL UF2F UF2I UF2IP UF2FP UFRND VOTE VOTEU REDUX FADD FADD32I FMUL FMUL32I FFMA
FFMA32I FMNMX FSEL FSET FSETP FSWZADD IDP IDP4A HMNMX2 HSET2 HSETP2 HADD2 HADD2_32I HFMA2
HFMA2_32I HMUL2 HMUL2_32I FHADD FHFMA I2FP I2IP F2IP I2I DADD DMUL DFMA DSETP CLMAD IMMA HMMA
QMMA MXQMMA OMMA DMMA` plus the MIO-pipe
`F2F F2I FRND BREV FLO POPC FCHK I2F SHFL MATCH MUFU`.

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
3. **Pin the uniformly-undefined fields** (`UPRMT` `idx=1`, `UIMNMX`/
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
- **Superseded (2026-11): `HADD2`/`HFMA2`/`HMUL2` `.SAT` was reported as a broken 1.0/0.0 erratum.**
  Values inside `[0.0, 1.0]` (`0.25`, `0.5`, `0.75`) pass through unchanged; `.SAT` is standard
  PTX/IEEE unit-interval clamping `clamp(x, 0.0, 1.0)` (`NaN → 0.0`).
- **Superseded (2026-11): `HSET2` `Bop` was reported as acting against its enum names.**
  `Pp` is an input predicate combined per-lane with the compare (`(Ra.hN <cmp> Rc.hN) <bop> Pp`);
  the earlier probe only passed `Pp = PT` (`1`).
- **Superseded (2026-11): `USEL.64` register false path was reported as duplicating `{URb, URb}`.**
  `test_usel.py` had a self-bug (`UMOV UR9, UR8` clobbering `UR9` before `USEL.64`); using a
  disjoint scratch register confirms `{URb, URb+1}` is read intact on both paths.
- **Superseded (2026-11): `UPRMT` bit 3 was reported as forcing `0x00` except `0xF → 0xFF`.**
  Bit 3 is sign-extension of the selected byte (`0xFF` if MSB of `byte[sel & 7]` is 1, else `0x00`).
- **Superseded (2026-11): `DSETP.MIN`/`DSETP.MAX` were guessed as constant `F`/`T`.**
  They are IEEE-754 minNum/maxNum select helpers (`Pu` = select `Ra`, `Pv` = both operands NaN).
