# IMMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IMMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x237`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer tensor-core MMA:** `D = A × B + C`, warp-collective like HMMA, with `M = 8`
(dense) or 16 (sparse), `N = 8`, `K ∈ {16, 32, 64}`; A/B are integer u8/s8 (the enum carries
only `U8 = 0`, `S8 = 1`, independently for A and B) and C/D accumulate in s32.  The dump's
two CLASSes share one opcode `0x237`: sparsity is signalled by the `sp` slot wired to bit
[72], not by a separate opcode, and there are no indexed-RF variants
([`sm90/instr/imma.md`](../../sm90/instr/imma.md) § Variant overview).

Size is a non-contiguous 3-bit field at [86:85,75]: dense `8816 = 0`, `16816 = 4`,
`16832 = 5`; sparse `8832 = 2`, `16832 = 5`, `16864 = 6`.  `sat` [82] selects the saturating
form.  The layout qualifiers are single-value encodings — `ROW` (`row_A`, [73] = 0) on `Ra`
and `COL` (`col_B`, [74] = 1) on `Rb` — so the assembler rejects an `IMMA` that omits them
([`test_imma_syntax.py`](../../../tests/asm_construct/test_imma_syntax.py)).  As on HMMA,
`opex` is wired to `reuse_src_b` only ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)
§ Tensor admission and subpipes).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IMMA.16816.U8.U8` runs on a tensor subpipe distinct from
  HMMA/QMMA: it increments `tensor_subpipe_imma` and occupies 16 active cycles per
  instruction versus 32 for HMMA/QMMA in these forms (8192 tensor-active cycles for one
  warp × 512 instructions, 16384 for a two-warp pair)
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Tensor extension).
- **RTX 5090** — a same-subcore IMMA pair costs 22903 math-stalled warp events against
  22484 for the `@P6` predicated-off contender, while `tensor_subpipe_imma` stays exactly
  16384 in every case: the tensor pipe is reserved before effective predication
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Tensor extension).
- **RTX 5090** — the HMMA/QMMA and IMMA subpipes partially overlap (24576 summed subpipe
  cycles against about 19528 overall tensor activity for the mixed pair) yet a same-subcore
  mixed pair adds about 9300 math-throttle events, i.e. a common tensor admission level
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission).
- **RTX 5090** — cold A/B/C sources cost 1.77 clocks/instruction over the all-RZ form,
  identical on the full-rate RTX PRO 6000 (1.77), i.e. less RF row demand than HMMA/QMMA
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission).
- **RTX 5090** — burst admission is `T(0)=5`, `T(1)=6`, `T(2)=22` and then exactly 16
  clocks/instruction, so one warp sees a single active IMMA leaf credit
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **RTX 5090** — result retirement joins the parity-bank commit service at phases 3/7/11
  (HMMA/QMMA: 2/6/10), one clock later with a GPR destination than with RZ, and it is not
  covered by the general scoreboards (§ Tensor operand and result connection to the RF of
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)).
- **Not measured**: no bit-exact functional check of IMMA's arithmetic is recorded — the
  only IMMA-specific test is the `.ROW`/`.COL` encoding regression above, and the pipe
  probes use predicated-off or unconsumed destinations.
- **RTX 5090 (GB202, sm_120)** — minimal warp-wide functional check verified: `IMMA.16816.S8.S8` (`1s * 2s, K=16`) produces exact `(32, 32, 32, 32)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/imma.md`](../../sm90/instr/imma.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) | mentions `IMMA` 20× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `IMMA` 19× |
| architecture note | [`sm100/instr/imma.md`](../../sm100/instr/imma.md) | mentions `IMMA` 2× |
| test / probe | [`tests/asm_construct/test_imma_syntax.py`](../../../tests/asm_construct/test_imma_syntax.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_tensor_admission_depth.py`](../../../tests/asm_construct/probe_tensor_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_tensor_math_throttle.py`](../../../tests/asm_construct/probe_tensor_math_throttle.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `imma_` | `0x237` | `[/size] [/srcFmtA] [/srcFmtB] /SAT("nosat"):SAT :Rd :Ra [/row_A] :Rb [/col_B] :Rc [!]:UPp` |
| `imma_sp_` | `0x237` | `[/sp] /SPFORMAT("TID"):spformat [/size] [/srcFmtA] [/srcFmtB] /SAT("nosat"):SAT :Rd :Ra [/row_A] :Rb [/col_B] :Rc [!]:UPp :Re *:id` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `128` |
| `ILABEL_Ra_SIZE` | `64 + (((size==`SIZE_16816_16832_imma@"16832")) && ((srcFmtB==`SRCFMTA_U8_S8@U8) || (srcFmtB==`SRCFMTA_U8_S8@S8)) && ((srcFmtA==`SRCFMTA_U8_S8@U8) || (srcFmtA==`SRCFMTA_U8_S8@S8)))*64`, `64 + (((size==`SIZE_16832_16864_imma@"16864")) && ((srcFmtB==`SRCFMTA_U8_S8@U8) || (srcFmtB==`SRCFMTA_U8_S8@S8)) && ((srcFmtA==`SRCFMTA_U8_S8@U8) || (srcFmtA==`SRCFMTA_U8_S8@S8)))*64` |
| `ILABEL_Rb_SIZE` | `32 + (((size==`SIZE_16816_16832_imma@"16832")) && ((srcFmtB==`SRCFMTA_U8_S8@U8) || (srcFmtB==`SRCFMTA_U8_S8@S8)) && ((srcFmtA==`SRCFMTA_U8_S8@U8) || (srcFmtA==`SRCFMTA_U8_S8@S8)))*32`, `64 + (((size==`SIZE_16832_16864_imma@"16864")) && ((srcFmtB==`SRCFMTA_U8_S8@U8) || (srcFmtB==`SRCFMTA_U8_S8@S8)) && ((srcFmtA==`SRCFMTA_U8_S8@U8) || (srcFmtA==`SRCFMTA_U8_S8@S8)))*64` |
| `ILABEL_Rc_SIZE` | `128` |
| `ILABEL_Re_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `64 + (((size==`SIZE_16816_16832_imma@"16832")) && ((srcFmtB==`SRCFMTA_U8_S8@U8) || (srcFmtB==`SRCFMTA_U8_S8@S8)) && ((srcFmtA==`SRCFMTA_U8_S8@U8) || (srcFmtA==`SRCFMTA_U8_S8@S8)))*64`, `64 + (((size==`SIZE_16832_16864_imma@"16864")) && ((srcFmtB==`SRCFMTA_U8_S8@U8) || (srcFmtB==`SRCFMTA_U8_S8@S8)) && ((srcFmtA==`SRCFMTA_U8_S8@U8) || (srcFmtA==`SRCFMTA_U8_S8@S8)))*64` |
| `ISRC_B_SIZE` | `32 + (((size==`SIZE_16816_16832_imma@"16832")) && ((srcFmtB==`SRCFMTA_U8_S8@U8) || (srcFmtB==`SRCFMTA_U8_S8@S8)) && ((srcFmtA==`SRCFMTA_U8_S8@U8) || (srcFmtA==`SRCFMTA_U8_S8@S8)))*32`, `64 + (((size==`SIZE_16832_16864_imma@"16864")) && ((srcFmtB==`SRCFMTA_U8_S8@U8) || (srcFmtB==`SRCFMTA_U8_S8@S8)) && ((srcFmtA==`SRCFMTA_U8_S8@U8) || (srcFmtA==`SRCFMTA_U8_S8@S8)))*64` |
| `ISRC_C_SIZE` | `128` |
| `ISRC_E_SIZE` | `32` |
| `MASK_INSTR_PREDICATE` | `((spformat == `SPFORMAT@REGOFFSET))` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@IMMA_Rb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`imma_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [72:72] | `e` | 1 | 0 |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [86:85]+[75:75] | `size` | 3 | `size` |
| [83:83]+[77:76] | `srcFmtA` | 3 | `srcFmtA` |
| [84:84]+[79:78] | `srcFmtB` | 3 | `srcFmtB` |
| [82:82] | `memdesc` | 1 | `SAT` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | `row_A` |
| [39:32] | `Rb` | 8 | `Rb` |
| [74:74] | `watch` | 1 | `col_B` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_3(batch_t,usched_info,reuse_src_b) |
| [90:87] | `op` | 4 | TABLES_Pnz_0(UPp@not,UPp) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `imma_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `imma_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtA field value |
| `imma_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtB field value |
| `imma_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imma_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imma_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imma_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imma_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imma_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imma_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `imma_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imma_` | `OOR_REG_ERROR` | Register is out of range |
| `imma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `imma_` | `OOR_REG_ERROR` | Register is out of range |
| `imma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `imma_` | `OOR_REG_ERROR` | Register is out of range |
| `imma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `imma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `imma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtA field value |
| `imma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtB field value |
| `imma_sp_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imma_sp_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imma_sp_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imma_sp_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imma_sp_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `imma_sp_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imma_sp_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imma_sp_` | `OOR_REG_ERROR` | Register Re is out of range |
| `imma_sp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `imma_sp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `imma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `imma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `imma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `imma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `imma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `imma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `imma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `imma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .16832 with 8-bit data requires id2 <= 1) |
| `imma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .16864 with 8-bit data requires id2 == 0) |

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
