# LEA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`LEA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x211`, `0x411`, `0x811`, `0x1c11`, **20 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Shift-add address arithmetic:** `Rd = (Ra << N) + Rb (+ Rc)`, with the scale `N` a 5-bit unsigned
immediate (`scaleU5`, bits [79:75], 0–31) ([`sm90/instr/lea.md`](../../sm90/instr/lea.md) § Variant overview).

- **LO** — two sources, `Rc` hardwired to RZ (encoded `*255`), 32-bit result `Rd = (Ra << N) + Rb`;
  `Pu` is the carry-out of the low-32 addition.
- **HI** — three sources; forms `hi = (((Rc << 32) | Ra) << N) >> 32` (`((Ra << N) >> 32) | (Rc << N)`)
  and computes `Rd = hi + Rb` (wrapping 32-bit).
- **`.SX32`** — sign-extends the intermediate 64-bit result (signed 32→64 widening shift-add;
  available on plain `LEA.HI`, not `.HI.X`).
- **`.X`** — `[~]` bitwise invert replaces `[-]` negate, and `Pp` is a 1-bit carry-in added to the
  sum: for `LEA.HI.X`, `Rd = (~hi if invA else hi) + (~Rb if invB else Rb) + Pp` (wrapping 32-bit),
  where `invA` (`~Ra`) inverts the entire shifted high word `hi = (((Rc << 32) | Ra) << N) >> 32`.

The negate bits are `-Ra` at [72] and `-Rb` at [63]; both together is an illegal encoding (`nA-Rb` /
`Ra-nB` in the dump's conditions), and the `.X` overlay mirrors that as `invA-Rb` / `Ra-invB`.  The sm_120
dump has 20 CLASS over four opcode values — `lea_lo_noimm__RRR_RRR` / `lea_hi_noimm__RRR_RRR` (`0x211`),
`lea_hi_imm__RRuI_RRI` (`0x411`), `lea_*_imm__RuIR_RIR` (`0x811`) and the uniform-source
`lea_*_noimm__RUR_RUR` (`0x1c11`), each in plain/`.X`/`.SX32` flavours.  The sm_90 constant-bank shapes
`RCR` (`0xa11`) and `RCxR` (`0x1a11`) are **absent** from sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — LO semantics verified on silicon for `N` = 0, 1, 4, 31 and for both
  operand negates; **`Pu` is the carry-out of the low-32 addition** — `0xFFFFFFFF + 1` sets it, while bits
  shifted out of `Ra` (`0x80000000 << 1`) do **not** — so the note's "overflow from the 64-bit
  intermediate" reading was imprecise ([`sm90/instr/lea.md`](../../sm90/instr/lea.md) § Verified semantics
  (SM120, tests/asm_construct/test_lea.py)).
- **RTX 5090** — HI on sm_120 is `((Ra << N) >> 32) + Rb + (Rc << N)` as a 32-bit wrapping add, verified on
  27 value sets: the `Rc` operand is *shifted by N* and the shifted-out high bits of `Ra` are added in,
  which contradicts the sm_90 note's `high32((Ra<<N)+Rb+Rc)` formula and is an arch difference, not a
  wording slip ([`sm90/instr/lea.md`](../../sm90/instr/lea.md) § Verified semantics).
- **RTX 5090 (GB202, sm_120)** — `LEA.HI.X` with plain, `~Ra`, and `~Rb` across `Pp ∈ {0, 1}`
  verifies the exact formula `Rd = (~hi if invA else hi) + (~Rb if invB else Rb) + Pp` where
  `hi = (((Rc << 32) | Ra) << N) >> 32` (`~Ra` inverts the combined shifted high word, not `Ra`
  alone; [`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — `LEA` is an ALU-Heavy producer: gap 2 to an ALU-Heavy consumer, 3 fine / 4 safe to an
  ALU-Lite consumer and 3 fine / 4 safe to an FMA-Lite consumer
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — as a sustained ALU-Heavy consumer it re-confirms the WIDE split: the final WIDE low half
  becomes usable at nominal gap 3 (≈3.05 clocks) and the high half only at gap 5 (≈5.03 clocks), the latter
  re-tested with `LEA` after moving the second source to an even bank
  ([`../fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § WIDE low/high 到普通
  fixed leaf).

## sm_90 ↔ sm_120

Present in both dumps: **32** sm_90 CLASS variant(s) vs **20** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a11`, `0xa11`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/lea.md`](../../sm90/instr/lea.md) | the mnemonic's authoritative measured-behaviour note; sections: § Empirical confirmation (sm_90, CUDA 13.1), § Verified semantics (SM120, tests/asm_construct/test_lea.py) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm90/arch/usched_latency.md`](../../sm90/arch/usched_latency.md) | mentions `LEA` 10× |
| architecture note | [`cublas_fixed_raw_schedule_zh.md`](../cublas_fixed_raw_schedule_zh.md) | mentions `LEA` 5× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `LEA` 5× |
| test / probe | [`tests/asm_construct/test_lea.py`](../../../tests/asm_construct/test_lea.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alu_to_imad_raw.py`](../../../tests/asm_construct/probe_alu_to_imad_raw.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_wide_cross_issue_to_use.py`](../../../tests/asm_construct/probe_fixed_wide_cross_issue_to_use.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `lea_hi_imm__RRuI_RRI` | `0x411` | `[/hilo] :Rd :Pu [-] :Ra :Rb *:Sc *:scaleU5` |
| `lea_hi_imm__RuIR_RIR` | `0x811` | `[/hilo] :Rd :Pu [-] :Ra *:Sb :Rc *:scaleU5` |
| `lea_hi_imm_sx32__RuIR_RIR` | `0x811` | `[/hilo] [/sx32] :Rd :Pu [-] :Ra *:Sb *:scaleU5` |
| `lea_hi_imm_sx32_x__RuIR_RIR` | `0x811` | `[/hilo] [/X] [/sx32] :Rd :Pu [~] :Ra *:Sb *:scaleU5 [!]:Pp` |
| `lea_hi_imm_x__RRuI_RRI` | `0x411` | `[/hilo] [/X] :Rd :Pu [~] :Ra :Rb *:Sc *:scaleU5 [!]:Pp` |
| `lea_hi_imm_x__RuIR_RIR` | `0x811` | `[/hilo] [/X] :Rd :Pu [~] :Ra *:Sb :Rc *:scaleU5 [!]:Pp` |
| `lea_hi_noimm__RRR_RRR` | `0x211` | `[/hilo] :Rd :Pu [-] :Ra [-] :Rb :Rc *:scaleU5` |
| `lea_hi_noimm__RUR_RUR` | `0x1c11` | `[/hilo] :Rd :Pu [-] :Ra [-] :URb :Rc *:scaleU5` |
| `lea_hi_noimm_sx32__RRR_RRR` | `0x211` | `[/hilo] [/sx32] :Rd :Pu [-] :Ra [-] :Rb *:scaleU5` |
| `lea_hi_noimm_sx32__RUR_RUR` | `0x1c11` | `[/hilo] [/sx32] :Rd :Pu [-] :Ra [-] :URb *:scaleU5` |
| `lea_hi_noimm_sx32_x__RRR_RRR` | `0x211` | `[/hilo] [/X] [/sx32] :Rd :Pu [~] :Ra [~] :Rb *:scaleU5 [!]:Pp` |
| `lea_hi_noimm_sx32_x__RUR_RUR` | `0x1c11` | `[/hilo] [/X] [/sx32] :Rd :Pu [~] :Ra [~] :URb *:scaleU5 [!]:Pp` |
| `lea_hi_noimm_x__RRR_RRR` | `0x211` | `[/hilo] [/X] :Rd :Pu [~] :Ra [~] :Rb :Rc *:scaleU5 [!]:Pp` |
| `lea_hi_noimm_x__RUR_RUR` | `0x1c11` | `[/hilo] [/X] :Rd :Pu [~] :Ra [~] :URb :Rc *:scaleU5 [!]:Pp` |
| `lea_lo_imm__RuIR_RIR` | `0x811` | `/LOOnly("LO"):hilo :Rd :Pu [-] :Ra *:Sb *:scaleU5` |
| `lea_lo_imm_x__RuIR_RIR` | `0x811` | `/LOOnly("LO"):hilo [/X] :Rd :Pu [~] :Ra *:Sb *:scaleU5 [!]:Pp` |
| `lea_lo_noimm__RRR_RRR` | `0x211` | `/LOOnly("LO"):hilo :Rd :Pu [-] :Ra [-] :Rb *:scaleU5` |
| `lea_lo_noimm__RUR_RUR` | `0x1c11` | `/LOOnly("LO"):hilo :Rd :Pu [-] :Ra [-] :URb *:scaleU5` |
| `lea_lo_noimm_x__RRR_RRR` | `0x211` | `/LOOnly("LO"):hilo [/X] :Rd :Pu [~] :Ra [~] :Rb *:scaleU5 [!]:Pp` |
| `lea_lo_noimm_x__RUR_RUR` | `0x1c11` | `/LOOnly("LO"):hilo [/X] :Rd :Pu [~] :Ra [~] :URb *:scaleU5 [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@LEA_Imm_Rc`, ``SIDL_NAMES@LEA_Rb_Imm`, ``SIDL_NAMES@LEA_Rb_Rc`, ``SIDL_NAMES@LEA_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`lea_hi_imm__RRuI_RRI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `hilo` |
| [74:74] | `watch` | 1 | 0 |
| [73:73] | `sz` | 1 | *0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | `Pu` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [71:64] | `Ra_URc` | 8 | `Rb` |
| [63:32] | `Ra_offset` | 32 | `Sc` |
| [79:75] | `scaleU5` | 5 | `scaleU5` |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_8(batch_t,usched_info,reuse_src_a,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `lea_hi_imm__RRuI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_imm__RRuI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_imm__RRuI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lea_hi_imm__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `lea_hi_imm__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_imm__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_imm__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_imm__RuIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lea_hi_imm__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lea_hi_imm__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_imm_sx32__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_imm_sx32__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_imm_sx32__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lea_hi_imm_sx32__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_imm_sx32_x__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_imm_sx32_x__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_imm_sx32_x__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lea_hi_imm_sx32_x__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_imm_x__RRuI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_imm_x__RRuI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_imm_x__RRuI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lea_hi_imm_x__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `lea_hi_imm_x__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_imm_x__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_imm_x__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_imm_x__RuIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lea_hi_imm_x__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lea_hi_imm_x__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lea_hi_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lea_hi_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `lea_hi_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-Rb) |
| `lea_hi_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nB) |
| `lea_hi_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lea_hi_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lea_hi_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lea_hi_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `lea_hi_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |
| `lea_hi_noimm_sx32__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_noimm_sx32__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_noimm_sx32__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lea_hi_noimm_sx32__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `lea_hi_noimm_sx32__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm_sx32__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-Rb) |
| `lea_hi_noimm_sx32__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nB) |
| `lea_hi_noimm_sx32__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_noimm_sx32__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_noimm_sx32__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lea_hi_noimm_sx32__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lea_hi_noimm_sx32__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm_sx32__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `lea_hi_noimm_sx32__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |
| `lea_hi_noimm_sx32_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_noimm_sx32_x__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_noimm_sx32_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lea_hi_noimm_sx32_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `lea_hi_noimm_sx32_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm_sx32_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-Rb) |
| `lea_hi_noimm_sx32_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `lea_hi_noimm_sx32_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_noimm_sx32_x__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_noimm_sx32_x__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lea_hi_noimm_sx32_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lea_hi_noimm_sx32_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm_sx32_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `lea_hi_noimm_sx32_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invURb) |
| `lea_hi_noimm_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_noimm_x__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_noimm_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lea_hi_noimm_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lea_hi_noimm_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `lea_hi_noimm_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-Rb) |
| `lea_hi_noimm_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `lea_hi_noimm_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_hi_noimm_x__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_hi_noimm_x__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lea_hi_noimm_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lea_hi_noimm_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lea_hi_noimm_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_hi_noimm_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `lea_hi_noimm_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invURb) |
| `lea_lo_imm__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_lo_imm__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_lo_imm__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lea_lo_imm__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_lo_imm_x__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_lo_imm_x__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_lo_imm_x__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lea_lo_imm_x__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_lo_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_lo_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_lo_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lea_lo_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `lea_lo_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_lo_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-Rb) |
| `lea_lo_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nB) |
| `lea_lo_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_lo_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_lo_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lea_lo_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lea_lo_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_lo_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `lea_lo_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |
| `lea_lo_noimm_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_lo_noimm_x__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_lo_noimm_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lea_lo_noimm_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `lea_lo_noimm_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_lo_noimm_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-Rb) |
| `lea_lo_noimm_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `lea_lo_noimm_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lea_lo_noimm_x__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lea_lo_noimm_x__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lea_lo_noimm_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lea_lo_noimm_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lea_lo_noimm_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `lea_lo_noimm_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invURb) |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
