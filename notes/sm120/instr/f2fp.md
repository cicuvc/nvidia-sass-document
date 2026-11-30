# F2FP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`F2FP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x23e`, `0x43e`, `0x63e`, `0x83e`, `0xa3e`, `0xe3e`, `0x123e`, `0x143e`, `0x1c3e`, `0x1e3e`, **71 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Packed float↔float converter on the integer pipe:** F2FP converts *element pairs* held in one
32-bit register — two f32 to a packed f16/bf16/fp8/MX pair, or packed 8/4-bit sources to
f16x2/bf16x2 — as a coupled `int_pipe` op with no MUFU dispatch
([`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) § Semantics).

| field | bits (sm_120) | meaning |
|---|---|---|
| `merge` | [90:89],[78:78] | 0 `PACK_AB` (two f32 → pair), 1 `MERGE_C`, 2 `UNPACK_B` (8/4-bit src → f16x2/bf16x2), 3 `PACK_B` (f32 → TF32), 4 `UNPACK_B_MERGE_C`, 5 `PACK_AB_MERGE_C` |
| `dstfmt` / `srcfmt` | [87:85],[76:76] / [83:82],[74:73] | destination F16=0, BF16=1, E0M3=2, E2M1=3, TF32=5, E2M3=6, E3M2=7, E5M2=8, E4M3=9, E3M4=10, S2_6=11, E8=12; source F32, F16, E5M2, E4M3 plus the MX codes for the 4-bit family |
| `rndMode`, `relu`, `satfinite` | [81:79], [75], [77] | RN=0 (only legal value on the 8-bit families) or RZ=3; negatives → +0.0; saturate to finite — `SATNARROW` is the mx8-only narrowing form |
| `extract`, `selB`, `iswzC` | [72]/[88], [88]/[72], [26:24] | `.H0`/`.H1` half select, `.B0`–`.B3` byte select (4-bit upconvert), lane swizzle on the `_scale` operand C |

The sm_120 dump has **71 CLASS**; `dstfmt`/`srcfmt` widened to 4 bits (sm_90 had 3 and 2) for the
new formats: **`.E2M1` (MXFP4)** in the 4-bit up/downconvert families, **`.S2_6` (MX8)** in the
`SATNARROW` downconvert families, plus the MX/E8 codes and the `_scale` families taking a `ue8m0`
block scale in `Sc`/`URc`/`Rc`.  Hopper's `E6M9` (value 2) is gone, and the sm_90 const/cx shapes
are removed, leaving 5 (`RRR`, `RRI`, `RIR`, `RUR`, `RRU`), only 3 for base/tf32/upconvert
([`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) § sm90 vs sm120 (and sm100) differences).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `tests/asm_construct/test_f2fp.py` runs 41 hand-assembled cases,
  42/42 including probes, bit-exact against the reference model.  Probed formats: `F16`/`BF16` and
  `SATFINITE.E4M3/E5M2` on `F32.PACK_AB`(`_MERGE_C`, ±`.RELU`), `F16.UNPACK_B`/`_MERGE_C` from
  `E4M3`/`E5M2`, `TF32.F32.PACK_B`, and the 4-bit `E2M1` `PACK_AB_MERGE_C`/`UNPACK_B[.B0..B3]`
  ([`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) § Silicon-verified semantics (sm120 / RTX 5090)).
- **RTX 5090** — `Ra` is the upper lane, `Rb` the lower; f32→f16 NaN → `0x7FFF`, bf16 NaN →
  `0x7FC0`, fp8 NaN → `0x7F` (sign ignored); ±inf/overflow under `.SATFINITE` → ±maxnorm
  (`0x7E/0xFE`, `0x7B/0xFB`); `.RELU` → **+0.0** before rounding; `-0.0` → `0x80` preserved;
  subnormal f32 input flushes to ±0.
- **RTX 5090** — all three merge families land the conversion in `Rd[15:0]` with
  `Rd[31:16] = extract==H1 ? Rc[31:16] : Rc[15:0]`.  `TF32.F32` rounds **to nearest**
  (`1.0+3·2^-12` → `1.0+2^-10`), not truncating, though ptxas folds `cvt.rna.tf32` into a
  `LOP3 & 0xffffe000`; MXFP4 really executes — `E2M1.F32.PACK_AB_MERGE_C` puts a nibble pair in `Rd[7:0]`.
- **RTX 5090** — pipe-level: ALU Heavy (+128 on the `aluheavy` counter), 3 fine / **4 safe
  coarse** to ALU-Lite and FMA-Lite consumers, about 0.5 inst/clock before RF-source costs
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **H20 (sm_90)** — `E6M9` was silicon-verified on Hopper (34/34): bias-31, 6-bit exponent,
  9-bit mantissa, 1.0 → `0x3E00`, RNE ties-to-even, input FTZ, `.SATFINITE` max `0x7DFF`, and
  every shared behaviour tested on both H20 and the RTX 5090 is bit-identical
  ([`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) § Hopper-only: E6M9 — silicon-verified on H20).
- **Not probed**: the `_scale` (`ue8m0`) families, the `E0M3`/`E2M3`/`E3M2`/`E3M4`/`E8` codes, the mx8 `SATNARROW` downconvert and `iswzC`.
- **RTX 5090 (GB202, sm_120)** — MX8/FP6/UE8M0 formats verified: `E2M3` (`0x08`/`0x10`, `.SATFINITE` `0x1f`/`0x3f`), `E3M2` (`0x0c`/`0x10`, `.SATFINITE` `0x1f`/`0x3f`), and `E8` (`RP` `0x7f`/`0x81`, `RZ` `0x7f`/`0x80`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **61** sm_90 CLASS variant(s) vs **71** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR`, `RCxR`, `RRC`, `RRCx`.

Encodings/opcodes added on sm_120: `0x123e`, `0x143e`, `0xe3e`.

sm_90-only encodings: `0x163e`, `0x1a3e`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings, § Silicon-verified semantics (sm120 / RTX 5090), § Hopper-only: E6M9 — silicon-verified on H20 — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `F2FP` 3× |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `F2FP` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `F2FP` 3× |
| decoder | [`tools/decode_f2fp.py`](../../../tools/decode_f2fp.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_f2fp.py`](../../../tests/asm_construct/test_f2fp.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_f2fp_hopper.py`](../../../tests/asm_construct/test_f2fp_hopper.py) | exercises the instruction (presence only) |
| test / probe | [`tests/f2fp_test.cu`](../../../tests/f2fp_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `f2fp_4b_upconvert__RIR` | `0x83e` | `/RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Sb /B3B0("B0"):selB` |
| `f2fp_4b_upconvert__RRR` | `0x23e` | `/RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /B3B0("B0"):selB` |
| `f2fp_4b_upconvert__RUR` | `0x1c3e` | `/RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :URb /B3B0("B0"):selB` |
| `f2fp_4b_upconvert_scale__RIR` | `0xa3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Sb /B3B0("B0"):selB :Rc [/iswzC]` |
| `f2fp_4b_upconvert_scale__RRI` | `0xe3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /B3B0("B0"):selB :Sc [/iswzC]` |
| `f2fp_4b_upconvert_scale__RRR` | `0x63e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /B3B0("B0"):selB :Rc [/iswzC]` |
| `f2fp_4b_upconvert_scale__RRU` | `0x143e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /B3B0("B0"):selB :URc [/iswzC]` |
| `f2fp_4b_upconvert_scale__RUR` | `0x123e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :URb /B3B0("B0"):selB :Rc [/iswzC]` |
| `f2fp_8b_upconvert__RIR` | `0x83e` | `/RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Sb /EXTRACT("H0"):extract_B` |
| `f2fp_8b_upconvert__RRR` | `0x23e` | `/RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /EXTRACT("H0"):extract_B` |
| `f2fp_8b_upconvert__RUR` | `0x1c3e` | `/RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :URb /EXTRACT("H0"):extract_B` |
| `f2fp_8b_upconvert_scale__RIR` | `0xa3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Sb /EXTRACT("H0"):extract_B :Rc [/iswzC]` |
| `f2fp_8b_upconvert_scale__RRI` | `0xe3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /EXTRACT("H0"):extract_B :Sc [/iswzC]` |
| `f2fp_8b_upconvert_scale__RRR` | `0x63e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /EXTRACT("H0"):extract_B :Rc [/iswzC]` |
| `f2fp_8b_upconvert_scale__RRU` | `0x143e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /EXTRACT("H0"):extract_B :URc [/iswzC]` |
| `f2fp_8b_upconvert_scale__RUR` | `0x123e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :URb /EXTRACT("H0"):extract_B :Rc [/iswzC]` |
| `f2fp_E8_upconvert__RIR` | `0x83e` | `[/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Sb /EXTRACT("H0"):extract_B` |
| `f2fp_E8_upconvert__RRR` | `0x23e` | `[/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb /EXTRACT("H0"):extract_B` |
| `f2fp_E8_upconvert__RUR` | `0x1c3e` | `[/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :URb /EXTRACT("H0"):extract_B` |
| `f2fp__RIR` | `0x83e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Ra :Sb` |
| `f2fp__RRR` | `0x23e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Ra :Rb` |
| `f2fp__RUR` | `0x1c3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Ra :URb` |
| `f2fp_default_dst_src__RIR` *(ALT)* | `0x83e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT("F16"):dstfmt /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Ra :Sb` |
| `f2fp_default_dst_src__RRR` *(ALT)* | `0x23e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT("F16"):dstfmt /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Ra :Rb` |
| `f2fp_default_dst_src__RUR` *(ALT)* | `0x1c3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT("F16"):dstfmt /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Ra :URb` |
| `f2fp_f16_to_4b_downconvert__RIR` | `0x83e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Sb :Rc` |
| `f2fp_f16_to_4b_downconvert__RRI` | `0x43e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb :Sc` |
| `f2fp_f16_to_4b_downconvert__RRR` | `0x23e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb :Rc` |
| `f2fp_f16_to_4b_downconvert__RRU` | `0x1e3e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb :URc` |
| `f2fp_f16_to_4b_downconvert__RUR` | `0x1c3e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :URb :Rc` |
| `f2fp_f16_to_8b_downconvert__RIR` | `0x83e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Sb :Rc /EXTRACT("H0"):extract` |
| `f2fp_f16_to_8b_downconvert__RRI` | `0x43e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Rb :Sc /EXTRACT("H0"):extract` |
| `f2fp_f16_to_8b_downconvert__RRR` | `0x23e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Rb :Rc /EXTRACT("H0"):extract` |
| `f2fp_f16_to_8b_downconvert__RRU` | `0x1e3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Rb :URc /EXTRACT("H0"):extract` |
| `f2fp_f16_to_8b_downconvert__RUR` | `0x1c3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :URb :Rc /EXTRACT("H0"):extract` |
| `f2fp_f16_to_mx8_downconvert_scale__RIR` | `0x83e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Sb :Rc` |
| `f2fp_f16_to_mx8_downconvert_scale__RRI` | `0x43e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb :Sc` |
| `f2fp_f16_to_mx8_downconvert_scale__RRR` | `0x23e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb :Rc` |
| `f2fp_f16_to_mx8_downconvert_scale__RRU` | `0x1e3e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Rb :URc` |
| `f2fp_f16_to_mx8_downconvert_scale__RUR` | `0x1c3e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :URb :Rc` |
| `f2fp_f32_to_4b_downconvert__RIR` | `0x83e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :Sb :Rc` |
| `f2fp_f32_to_4b_downconvert__RRI` | `0x43e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :Rb :Sc` |
| `f2fp_f32_to_4b_downconvert__RRR` | `0x23e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :Rb :Rc` |
| `f2fp_f32_to_4b_downconvert__RRU` | `0x1e3e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :Rb :URc` |
| `f2fp_f32_to_4b_downconvert__RUR` | `0x1c3e` | `[/satfinite] /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :URb :Rc` |
| `f2fp_f32_to_8b_downconvert__RIR` | `0x83e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Ra :Sb :Rc /EXTRACT("H0"):extract` |
| `f2fp_f32_to_8b_downconvert__RRI` | `0x43e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Ra :Rb :Sc /EXTRACT("H0"):extract` |
| `f2fp_f32_to_8b_downconvert__RRR` | `0x23e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Ra :Rb :Rc /EXTRACT("H0"):extract` |
| `f2fp_f32_to_8b_downconvert__RRU` | `0x1e3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Ra :Rb :URc /EXTRACT("H0"):extract` |
| `f2fp_f32_to_8b_downconvert__RUR` | `0x1c3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RP_RZ("RN"):rndMode :Rd :Ra :URb :Rc /EXTRACT("H0"):extract` |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `0x83e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :Sb :Rc` |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `0x43e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :Rb :Sc` |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `0x23e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :Rb :Rc` |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `0x1e3e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :Rb :URc` |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `0x1c3e` | `/SATNARROW("SATNARROW"):satnarrow /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :Rd :Ra :URb :Rc` |
| `f2fp_merge_c__RIR` | `0x83e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Sb :Rc /EXTRACT("H0"):extract` |
| `f2fp_merge_c__RRI` | `0x43e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Rb :Sc /EXTRACT("H0"):extract` |
| `f2fp_merge_c__RRR` | `0x23e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Rb :Rc /EXTRACT("H0"):extract` |
| `f2fp_merge_c__RRU` | `0x1e3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Rb :URc /EXTRACT("H0"):extract` |
| `f2fp_merge_c__RUR` | `0x1c3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :URb :Rc /EXTRACT("H0"):extract` |
| `f2fp_merge_c_default_dst_src__RIR` *(ALT)* | `0x83e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT("F16"):dstfmt /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Sb :Rc /EXTRACT("H0"):extract` |
| `f2fp_merge_c_default_dst_src__RRI` *(ALT)* | `0x43e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT("F16"):dstfmt /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Rb :Sc /EXTRACT("H0"):extract` |
| `f2fp_merge_c_default_dst_src__RRR` *(ALT)* | `0x23e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT("F16"):dstfmt /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Rb :Rc /EXTRACT("H0"):extract` |
| `f2fp_merge_c_default_dst_src__RRU` *(ALT)* | `0x1e3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT("F16"):dstfmt /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Rb :URc /EXTRACT("H0"):extract` |
| `f2fp_merge_c_default_dst_src__RUR` *(ALT)* | `0x1c3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT("F16"):dstfmt /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :URb :Rc /EXTRACT("H0"):extract` |
| `f2fp_tf32__RIR` | `0x83e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Sb` |
| `f2fp_tf32__RRR` | `0x23e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Rb` |
| `f2fp_tf32__RUR` | `0x1c3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :URb` |
| `f2fp_tf32_default_src__RIR` *(ALT)* | `0x83e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Sb` |
| `f2fp_tf32_default_src__RRR` *(ALT)* | `0x23e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :Rb` |
| `f2fp_tf32_default_src__RUR` *(ALT)* | `0x1c3e` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] /F32ONLY_f2fp("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :Rd :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MASK_INSTR_PREDICATE` | `((dstfmt == `DSTFMT@E0M3)||(dstfmt == `DSTFMT@E3M4)||(dstfmt == `DSTFMT@S2_6))`, `((dstfmt == `DSTFMT_E0M3_E2M1@E0M3))`, `((dstfmt == `DSTFMT_E2M3_E3M2_E5M2_E4M3_E3M4_E8@E3M4))`, `((dstfmt == `S2_6ONLY@S2_6))`, `((srcfmt == `SRCFMT_E0M3_E2M1@E0M3))`, … (+2) |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@F2FP_Ib`, ``SIDL_NAMES@F2FP_Ic`, ``SIDL_NAMES@F2FP_Rb`, ``SIDL_NAMES@F2FP_URb`, ``SIDL_NAMES@F2FP_URc`, … (+5) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`f2fp_4b_upconvert__RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:77] | `ntz` | 1 | 0 |
| [75:75] | `sz` | 1 | `relu` |
| [87:85]+[76:76] | `dstfmt` | 4 | *dstfmt |
| [83:82]+[74:73] | `srcfmt` | 4 | *srcfmt |
| [90:89]+[78:78] | `merge` | 3 | *merge |
| [81:79] | `rndMode` | 3 | `rndMode` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | *255 |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [88:88]+[72:72] | `selB` | 2 | `selB` |
| [71:64] | `Ra_URc` | 8 | *255 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `f2fp_4b_upconvert__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_4b_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_4b_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_4b_upconvert__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_4b_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_4b_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_4b_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_4b_upconvert__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_4b_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_4b_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_4b_upconvert_scale__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_4b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_4b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_4b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_4b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_4b_upconvert_scale__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_4b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_4b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_4b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_4b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_4b_upconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_4b_upconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_4b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_4b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `f2fp_4b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_4b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_4b_upconvert_scale__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_4b_upconvert_scale__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_4b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_4b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_4b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_4b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_4b_upconvert_scale__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_4b_upconvert_scale__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_4b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_4b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_4b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_4b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_4b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_8b_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_8b_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_8b_upconvert__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_8b_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_8b_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_8b_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_8b_upconvert__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_8b_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_8b_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_8b_upconvert_scale__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_8b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_8b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_8b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_8b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_8b_upconvert_scale__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_8b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_8b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_8b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_8b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_8b_upconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_8b_upconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_8b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_8b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `f2fp_8b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_8b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_8b_upconvert_scale__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_8b_upconvert_scale__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_8b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_8b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_8b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_8b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_8b_upconvert_scale__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_8b_upconvert_scale__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_8b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `f2fp_8b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_8b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_8b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_8b_upconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_E8_upconvert__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_E8_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_E8_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_E8_upconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_E8_upconvert__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_E8_upconvert__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_E8_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_E8_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_E8_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_E8_upconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_E8_upconvert__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_E8_upconvert__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_E8_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_E8_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_E8_upconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `f2fp__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2fp__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `f2fp__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_default_dst_src__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `f2fp_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_default_dst_src__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_default_dst_src__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2fp_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_default_dst_src__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_default_dst_src__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `f2fp_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_4b_downconvert__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_f16_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_4b_downconvert__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_f16_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_4b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_4b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `f2fp_f16_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_4b_downconvert__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_4b_downconvert__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_f16_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_f16_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_4b_downconvert__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_f16_to_4b_downconvert__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_f16_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_8b_downconvert__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP16->E8 not allowed) |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f16_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f16_to_8b_downconvert__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_8b_downconvert__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP16->E8 not allowed) |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f16_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f16_to_8b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_8b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_8b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP16->E8 not allowed) |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f16_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f16_to_8b_downconvert__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_8b_downconvert__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_8b_downconvert__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP16->E8 not allowed) |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f16_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f16_to_8b_downconvert__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_8b_downconvert__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_f16_to_8b_downconvert__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP16->E8 not allowed) |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f16_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f16_to_mx8_downconvert_scale__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_f16_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_f16_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `f2fp_f16_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_f16_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f16_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_f16_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f16_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f16_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_4b_downconvert__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_4b_downconvert__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `f2fp_f32_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_4b_downconvert__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_4b_downconvert__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2fp_f32_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_4b_downconvert__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_4b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_4b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `f2fp_f32_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_4b_downconvert__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_4b_downconvert__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_4b_downconvert__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_f32_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2fp_f32_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_4b_downconvert__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_4b_downconvert__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_f32_to_4b_downconvert__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `f2fp_f32_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_4b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_8b_downconvert__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_8b_downconvert__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f32_to_8b_downconvert__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f32_to_8b_downconvert__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_8b_downconvert__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_8b_downconvert__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f32_to_8b_downconvert__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f32_to_8b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_8b_downconvert__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_8b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_8b_downconvert__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f32_to_8b_downconvert__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f32_to_8b_downconvert__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_8b_downconvert__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_8b_downconvert__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_8b_downconvert__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f32_to_8b_downconvert__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f32_to_8b_downconvert__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_8b_downconvert__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_8b_downconvert__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_f32_to_8b_downconvert__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU not allowed with E8 destination) |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use SATFINITE) |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP6 destination must use RN) |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: FP8 destination must use RN or RP) |
| `f2fp_f32_to_8b_downconvert__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: E8 destination must use RZ or RP) |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_f32_to_mx8_downconvert_scale__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_merge_c__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_merge_c__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_merge_c__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_merge_c__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_merge_c__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_merge_c__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `f2fp_merge_c__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_merge_c__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_merge_c__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_merge_c__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_merge_c__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_merge_c__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_merge_c__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c_default_dst_src__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_merge_c_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_merge_c_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c_default_dst_src__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_merge_c_default_dst_src__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_merge_c_default_dst_src__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c_default_dst_src__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c_default_dst_src__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_merge_c_default_dst_src__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_merge_c_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `f2fp_merge_c_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c_default_dst_src__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_merge_c_default_dst_src__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2fp_merge_c_default_dst_src__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_merge_c_default_dst_src__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c_default_dst_src__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_merge_c_default_dst_src__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_merge_c_default_dst_src__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2fp_merge_c_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `f2fp_merge_c_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_merge_c_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_merge_c_default_dst_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_tf32__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_tf32__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_tf32__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_tf32__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_tf32__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_tf32__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_tf32__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_tf32__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_tf32__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_tf32_default_src__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_tf32_default_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_tf32_default_src__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2fp_tf32_default_src__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `f2fp_tf32_default_src__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2fp_tf32_default_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2fp_tf32_default_src__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2fp_tf32_default_src__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2fp_tf32_default_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `f2fp_tf32_default_src__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
