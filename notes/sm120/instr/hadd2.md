# HADD2 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`HADD2` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x230`, `0x430`, `0x1e30`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Packed FP16x2 add:** `Rd.h0 = Ra.h0 + Rc.h0` and `Rd.h1 = Ra.h1 + Rc.h1` — two
independent binary16 additions on the halfword pairs of two registers.  `iswzA`/`iswzB`
select which halfword of `Ra`/`Rc` feeds each output lane (`H1_H0`, `H0_H0`, `H1_H1`), with
the `C`-side swizzle carried in the `iswzB_as_C` slot.  Negate/absolute apply per operand.
`.SAT` applies standard PTX/IEEE floating-point unit-interval saturation `clamp(x, 0.0, 1.0)`
per lane (`NaN → +0.0`, `-∞ → +0.0`, `+∞ → 1.0`).

The `.F32` output form is a different operation: it writes one binary32 accumulator
`Rd.f32 = float(Rc.h{sel})`, with `Ra` constrained to `RZ` + negate = 1 (the cublas widening
idiom `HADD2.F32 Rd, -RZ, Rs.H0_H0`); `.BF16_V2` selects the bf16x2 datapath and forbids
`.FTZ`/`.SAT`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — per-lane add, negate, absolute and `iswz` on both operands
  verified in a hand-built ELF: `(2,5)+(3,7) = (5,12)`, `-2+3 / -5+7 = (1,2)`,
  `Ra.H0_H0 → (5,9)`, `Rc.H0_H0 → (5,8)`
  ([`sm90/instr/hadd2.md`](../../sm90/instr/hadd2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — `.FTZ` flushes denormal inputs, the plain form preserves them.
- **RTX 5090 (GB202, sm_120)** — `.SAT` is standard unit-interval clamping `clamp(x, 0.0, 1.0)`
  per lane: `(-0.5, 0.25) → (0.0, 0.25)`, `(0.5, 0.75) → (0.5, 0.75)`, `(1.0, 1.5) → (1.0, 1.0)`,
  `(NaN, -inf) → (0.0, 0.0)`, and `65500 + 100 → 1.0` (not an erratum; an earlier note only
  tested values outside `[0.0, 1.0]`;
  [`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **Compiler behaviour (ptxas on the sm_90 dump)** — plain `HADD2` is never emitted: PTX
  `add.f16x2` lowers to `HFMA2.MMA Rd, Ra, 1, 1, Rc`, and `.sat`/`.ftz` only change that
  instruction's suffixes.  `HADD2.F32` *is* emitted, for FP16→FP32 widening.
- **Scheduling** — the static table gives `FP16_OPS` true latency 5–8, output 1–2 and
  anti 1–2 ([`sm90/instr/hadd2.md`](../../sm90/instr/hadd2.md) § Latency); the measured
  coupled-FP model is a universal t+2 result broadcast with the `.F32` form crossing into
  the FP32 datapath ([`fp16_latency.md`](../fp16_latency.md)).

## sm_90 ↔ sm_120

Present in both dumps: **11** sm_90 CLASS variant(s) vs **12** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RC`, `RCx`.

sm_90-only encodings: `0x1630`, `0x630`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hadd2.md`](../../sm90/instr/hadd2.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Compiler behavior (ptxas, sm_90, CUDA 13.1), § Verified encodings (cuobjdump, sm_90), § Verified: semantics verified (SM120, clean hand-built ELF, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `HADD2` 9× |
| architecture note | [`sm90/arch/pipe_forward_survey.md`](../../sm90/arch/pipe_forward_survey.md) | mentions `HADD2` 9× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `HADD2` 7× |
| decoder | [`tools/decode_hadd2.py`](../../../tools/decode_hadd2.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_hadd2_hmul2.py`](../../../tests/asm_construct/test_hadd2_hmul2.py) | exercises the instruction (presence only) |
| test / probe | [`tests/hadd2_test.cu`](../../../tests/hadd2_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_issue_to_use.py`](../../../tests/asm_construct/probe_fixed_issue_to_use.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hadd2_F32__RI` | `0x430` | `[/ofmt] /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] :Ra /ISWZA("H1_H0"):iswzA F16Imm(64):Sc` |
| `hadd2_F32__RR` | `0x230` | `[/ofmt] /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C` |
| `hadd2_F32__RU` | `0x1e30` | `[/ofmt] /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |
| `hadd2_F32_fixed__RR` *(ALT)* | `0x230` | `[/ofmt] /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C` |
| `hadd2_F32_fixed__RU` *(ALT)* | `0x1e30` | `[/ofmt] /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |
| `hadd2_F32i_` *(ALT)* | `0x430` | `[/ofmt] /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] :Ra /ISWZA("H1_H0"):iswzA F16Imm(64):Sb F16Imm(64):Sc` |
| `hadd2__RI` | `0x430` | `/OFMT_DIST("F16_V2"):ofmt /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1` |
| `hadd2__RR` | `0x230` | `/OFMT_DIST("F16_V2"):ofmt /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C` |
| `hadd2__RU` | `0x1e30` | `/OFMT_DIST("F16_V2"):ofmt /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |
| `hadd2_fixed__RI` *(ALT)* | `0x430` | `/OFMT_DIST("F16_V2"):ofmt /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1` |
| `hadd2_fixed__RR` *(ALT)* | `0x230` | `/OFMT_DIST("F16_V2"):ofmt /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C` |
| `hadd2_fixed__RU` *(ALT)* | `0x1e30` | `/OFMT_DIST("F16_V2"):ofmt /FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `16`, `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@HADD2_Imm`, ``SIDL_NAMES@HADD2_Rb`, ``SIDL_NAMES@HADD2_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hadd2_F32__RI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [85:85]+[78:78] | `ofmt` | 2 | *ofmt |
| [80:80] | `ftz` | 1 | `ftz` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [75:74] | `iswzA` | 2 | `iswzA` |
| [47:32] | `Sb` | 16 | `Sc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `hadd2_F32__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_F32__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_F32__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_F32__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `hadd2_F32__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is non negative) |
| `hadd2_F32__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is not RZ) |
| `hadd2_F32__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_F32__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_F32__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_F32__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hadd2_F32__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hadd2_F32__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `hadd2_F32__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2_F32__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is non negative) |
| `hadd2_F32__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is not RZ) |
| `hadd2_F32__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_F32__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_F32__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_F32__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hadd2_F32__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hadd2_F32__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `hadd2_F32__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is non negative) |
| `hadd2_F32__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is not RZ) |
| `hadd2_F32_fixed__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_F32_fixed__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_F32_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_F32_fixed__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hadd2_F32_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hadd2_F32_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `hadd2_F32_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2_F32_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is non negative) |
| `hadd2_F32_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is not RZ) |
| `hadd2_F32_fixed__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_F32_fixed__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_F32_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_F32_fixed__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hadd2_F32_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hadd2_F32_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `hadd2_F32_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is non negative) |
| `hadd2_F32_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is not RZ) |
| `hadd2_F32i_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_F32i_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_F32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_F32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `hadd2_F32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is non negative) |
| `hadd2_F32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32 if Ra is not RZ) |
| `hadd2_F32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed specification: #imm16H1 cannot be nonZero |
| `hadd2__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hadd2__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hadd2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hadd2__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hadd2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hadd2__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hadd2__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hadd2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hadd2__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hadd2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hadd2__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hadd2__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hadd2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hadd2_fixed__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_fixed__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hadd2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hadd2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hadd2_fixed__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_fixed__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_fixed__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hadd2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hadd2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hadd2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hadd2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hadd2_fixed__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_fixed__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_fixed__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hadd2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hadd2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hadd2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hadd2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
