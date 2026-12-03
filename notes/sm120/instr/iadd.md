# IADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x235`, `0x835`, `0x1c35`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Legacy two-input integer add:** `Rd = (±Ra) + (±Rb)` on 32-bit integers, with the carry of
the sum in the predicate output `Pu` (`PT`, the default, discards it — the `IADD3` convention).
Both sources take a `-` negate and negating them together is rejected
(`ILLEGAL_INSTR_ENCODING_ERROR`, reasons `nA-Rb` / `Ra-nB`,
[`sm90/instr/iadd.md`](../../sm90/instr/iadd.md) § Legal-encoding conditions); the `.X` CLASS
swaps the negates for ones-complement `[~]` inversions plus the `Pp`/`Pq` carry pair.

The sm_120 dump carries the immediate (`RsIR`), register (`RRR`) and uniform-register (`RUR`)
shapes, each plain and `.X`, plus a `[/size]` 64-bit set (`iadd_64_*`) with no sm_90
counterpart; the sm_90-only const-bank shapes (`RCR`, `RCxR`) are absent (*sm_90 ↔ sm_120*
below).  One source pair, one carry output: the third source and the second carry are `IADD3`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — dynamic leaf is **ALU Lite** (the ALU subpipe of physical
  Shared FMA Heavy): 128 instances increment
  `smsp__inst_executed_pipe_fmaheavy_subpipe_alulite`, while `IADD3` increments `aluheavy`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — bypass: an ALU-Lite `MOV` and an FMA-Lite `FADD` consumer see the sum at gap 2,
  an ALU-Heavy `IADD3` consumer at 3 fine / **4 safe coarse**, and gap 1 reads the old
  destination on every tested edge ([`alulite_latency.md`](../alulite_latency.md) § GPR
  results).
- **RTX 5090** — at the underscheduled `IADD -> IADD3` points the consumer reproducibly sees the
  addend `Ra` (`0x3f7fffff`) instead of the old destination (`0x40000000`) or the sum
  (`0x3f800000`): a routing transient, not delayed RF commit
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — `Pu` is timed independently of the sum: a selector operand or `P2R` sees it at
  3 fine / **4 coarse**, an instruction guard or a CBU branch only at 7 fine / **12 coarse**
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **RTX 5090** — sustained issue-to-use: gap 2/3 is *silently wrong* (dependent, independent and
  NOP streams cost the same, so there is no hardware interlock); the first sustained-correct gap
  is 4, ≈4.04 clocks ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md)
  § 普通 fixed scalar 结果).
- **RTX 5090** — admission: register `IADD` is in the `IADD`/`MOV`/`SEL` class with only about
  **3** effective outstanding operations alone (curve `47,49,51,54,58,62,…`), not the 5-credit
  class of `IADD32I`, `IMNMX` and `ISETP`
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: the `iadd_64_*` 64-bit shapes and the `.X` carry-in form.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `IADD` with `Pu` carry-out (`0xFFFFFFFF + 1 → 0, Pu = 1`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **12** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

Encodings/opcodes added on sm_120: `0x1c35`, `0x235`, `0x835`.

sm_90-only encodings: `0x1a10`, `0x1c10`, `0x210`, `0x810`, `0xa10`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/iadd.md`](../../sm90/instr/iadd.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm89/scalar_math_pipelines.md`](../../sm89/scalar_math_pipelines.md) | mentions `IADD` 25× |
| architecture note | [`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) | mentions `IADD` 15× |
| architecture note | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | mentions `IADD` 15× |
| test / probe | [`tests/asm_construct/probe_ffma_iadd_raw.py`](../../../tests/asm_construct/probe_ffma_iadd_raw.py) | exercises the instruction (presence only) |
| test / probe | [`tests/acq_fold_test.cu`](../../../tests/acq_fold_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alu_to_imad_raw.py`](../../../tests/asm_construct/probe_alu_to_imad_raw.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `iadd_64_imm__RsIR_RIR` | `0x835` | `[/size] :Rd :Pu [-] :Ra *:Sb` |
| `iadd_64_noimm__RRR_RRR` | `0x235` | `[/size] :Rd :Pu [-] :Ra [-] :Rb` |
| `iadd_64_noimm__RUR_RUR` | `0x1c35` | `[/size] :Rd :Pu [-] :Ra [-] :URb` |
| `iadd_64_x_imm__RIR_RIR` | `0x835` | `[/size] [/X] :Rd :Pu [~] :Ra *:Sb [!]:Pp` |
| `iadd_64_x_noimm__RRR_RRR` | `0x235` | `[/size] [/X] :Rd :Pu [~] :Ra [~] :Rb [!]:Pp` |
| `iadd_64_x_noimm__RUR_RUR` | `0x1c35` | `[/size] [/X] :Rd :Pu [~] :Ra [~] :URb [!]:Pp` |
| `iadd_imm__RsIR_RIR` | `0x835` | `:Rd :Pu [-] :Ra *:Sb` |
| `iadd_noimm__RRR_RRR` | `0x235` | `:Rd :Pu [-] :Ra [-] :Rb` |
| `iadd_noimm__RUR_RUR` | `0x1c35` | `:Rd :Pu [-] :Ra [-] :URb` |
| `iadd_x_imm__RIR_RIR` | `0x835` | `[/X] :Rd :Pu [~] :Ra *:Sb [!]:Pp` |
| `iadd_x_noimm__RRR_RRR` | `0x235` | `[/X] :Rd :Pu [~] :Ra [~] :Rb [!]:Pp` |
| `iadd_x_noimm__RUR_RUR` | `0x1c35` | `[/X] :Rd :Pu [~] :Ra [~] :URb [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Ra_SIZE` | `32`, `64` |
| `ILABEL_Rb_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32`, `64` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0`, `2` |
| `SIDL_NAME` | ``SIDL_NAMES@IADD_Imm`, ``SIDL_NAMES@IADD_Rb`, ``SIDL_NAMES@IADD_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`iadd_64_imm__RsIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | *size |
| [74:74] | `watch` | 1 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | `Pu` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `iadd_64_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_64_imm__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `iadd_64_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_64_imm__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `iadd_64_imm__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd_64_imm__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_64_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_64_noimm__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `iadd_64_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_64_noimm__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `iadd_64_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `iadd_64_noimm__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `iadd_64_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `iadd_64_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_64_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-Rb) |
| `iadd_64_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nB) |
| `iadd_64_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_64_noimm__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `iadd_64_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_64_noimm__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `iadd_64_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `iadd_64_noimm__RUR_RUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `iadd_64_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd_64_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_64_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `iadd_64_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |
| `iadd_64_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_64_x_imm__RIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `iadd_64_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_64_x_imm__RIR_RIR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `iadd_64_x_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd_64_x_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_64_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_64_x_noimm__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `iadd_64_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_64_x_noimm__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `iadd_64_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `iadd_64_x_noimm__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `iadd_64_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `iadd_64_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_64_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-Rb) |
| `iadd_64_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `iadd_64_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_64_x_noimm__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `iadd_64_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_64_x_noimm__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `iadd_64_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `iadd_64_x_noimm__RUR_RUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `iadd_64_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd_64_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_64_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `iadd_64_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invURb) |
| `iadd_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_imm__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd_imm__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `iadd_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `iadd_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-Rb) |
| `iadd_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nB) |
| `iadd_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `iadd_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `iadd_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |
| `iadd_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_x_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd_x_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `iadd_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `iadd_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-Rb) |
| `iadd_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `iadd_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `iadd_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `iadd_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invURb) |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `IADD` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/iadd.md`](../../sm90/instr/iadd.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
