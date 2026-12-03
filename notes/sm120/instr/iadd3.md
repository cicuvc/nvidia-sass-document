# IADD3 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IADD3` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x210`, `0x810`, `0x1c10`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Three-input integer add:** `Rd = (±Ra) + (±Rb) + (±Rc)`.  `Pu` is the carry of `Ra+Rb` (bit
32 of the 33-bit intermediate sum), `Pv` the carry of the three-way total, so `Pu+Pv ∈ {0,1,2}`;
`Ra` and `Rb` may not be negated together (`nA-Rb` / `Ra-nB`) while `Rc`'s negate is independent.
The `.X` CLASS switches all three sources to ones-complement `[~]` and makes the same slots a
carry chain, `Rd = Ra + Sb + Rc + Pu_in + Pv_in`, with the new carries in `Pp`/`Pq`
([`sm90/instr/iadd3.md`](../../sm90/instr/iadd3.md) § Variant overview, § Carry semantics).

The sm_120 dump keeps 6 CLASS — immediate, register and uniform-register, each plain and `.X` —
and drops the sm_90 const-bank shapes (`RCR`, `RCxR`); it is 32-bit only with no HI/WIDE form,
defaults both carries to `PT`, and fixes `dst_wr_sb`/`src_rel_sb` (no scoreboard barrier).

## Measured behaviour

- **RTX 5090 (GB202, sm_120, CUDA 12.8)** — hand-assembled battery: `5+3+1 = 9`, `Rc=RZ` gives
  `8`, negated `Rc` gives `0xFFFFFFFD`, three `0x80000000` give `Rd=0x80000000, Pu+Pv=1`, three
  `0xFFFFFFFF` give `Rd=0xFFFFFFFD, Pu+Pv=2`, and the `.X` chain turns `0xFFFFFFFF+1` into carry
  `1` ([`sm90/instr/iadd3.md`](../../sm90/instr/iadd3.md) § SM120 empirical verification).
- **RTX 5090** — dynamic leaf is **ALU Heavy** (`smsp__inst_executed_pipe_aluheavy`); every
  GPR-producing ALU-Heavy instruction reaches an `IADD3` consumer at **gap 2** (fine and coarse;
  gap 1 stale), and the carry `Pu` reaches the ALU-Heavy `P2R` path at **2** but an ALU-Lite
  selector at 3 fine / **4 coarse** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result
  matrix).
- **RTX 5090** — sustained issue-to-use is nominal gap 4, ≈4.04 clocks, after silently wrong
  schedules at gap 2/3 ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md)
  § 普通 fixed scalar 结果).
- **RTX 5090** — same-subcore self-pressure `E_dispatch +1.646`, `E_execute +0.309`,
  `E_total +1.955` victim cycles/instruction; an `IADD3` victim under an `FFMA` contender scores
  `+1.690` ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Preliminary
  naked-run matrix).
- **RTX 5090** — admission floor: 2E+1O `IADD3` runs 2.00 clocks/instruction and still 2.00
  after reusing one even source (≈0.5 inst/clock that is not RF collection), and
  `IADD3 Rd, R24, RZ, RZ` with a same-subcore second stream raises the victim from 2.02 to
  ≈3.54--4.0 while a different-subcore stream leaves it near 2
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Single-warp reuse
  discriminator); the homogeneous effective depth is about **12** operations per subcore
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: `.reuse`-bearing two-warp throughput (reuse schedules
  need `yield=0` and skew scheduler fairness).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a10`, `0xa10`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/iadd3.md`](../../sm90/instr/iadd3.md) | the mnemonic's authoritative measured-behaviour note; sections: § Pu and Pv: 2-bit carry output (verified), § Empirical confirmation (sm_90, CUDA 13.1), § Pu/Pv: 2-bit carry output — empirically verified, § SM120 empirical verification — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `IADD3` 25× |
| architecture note | [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) | mentions `IADD3` 24× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `IADD3` 21× |
| test / probe | [`tests/asm_construct/probe_iadd3_raw_pressure.py`](../../../tests/asm_construct/probe_iadd3_raw_pressure.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_iadd3.py`](../../../tests/asm_construct/test_iadd3.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_uiadd3.py`](../../../tests/asm_construct/test_uiadd3.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alu_to_imad_raw.py`](../../../tests/asm_construct/probe_alu_to_imad_raw.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `iadd3_imm__RsIR_RIR` | `0x810` | `:Rd :Pu :Pv [-] :Ra *:Sb [-] :Rc` |
| `iadd3_noimm__RRR_RRR` | `0x210` | `:Rd :Pu :Pv [-] :Ra [-] :Rb [-] :Rc` |
| `iadd3_noimm__RUR_RUR` | `0x1c10` | `:Rd :Pu :Pv [-] :Ra [-] :URb [-] :Rc` |
| `iadd3_x_imm__RIR_RIR` | `0x810` | `[/X] :Rd :Pu :Pv [~] :Ra *:Sb [~] :Rc [!]:Pp [!]:Pq` |
| `iadd3_x_noimm__RRR_RRR` | `0x210` | `[/X] :Rd :Pu :Pv [~] :Ra [~] :Rb [~] :Rc [!]:Pp [!]:Pq` |
| `iadd3_x_noimm__RUR_RUR` | `0x1c10` | `[/X] :Rd :Pu :Pv [~] :Ra [~] :URb [~] :Rc [!]:Pp [!]:Pq` |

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
| `SIDL_NAME` | ``SIDL_NAMES@IADD3_Imm`, ``SIDL_NAMES@IADD3_Rb`, ``SIDL_NAMES@IADD3_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`iadd3_imm__RsIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [74:74] | `watch` | 1 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | `Pu` |
| [86:84] | `cop` | 3 | `Pv` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [75:75] | `sz` | 1 | Rc@negate |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [79:77] | `Pq` | 3 | * 7 |
| [80:80] | `ftz` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `iadd3_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd3_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd3_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `iadd3_imm__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `iadd3_imm__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd3_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd3_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd3_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `iadd3_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `iadd3_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `iadd3_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd3_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-Rb) |
| `iadd3_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nB) |
| `iadd3_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd3_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd3_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `iadd3_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `iadd3_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `iadd3_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd3_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `iadd3_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |
| `iadd3_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd3_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd3_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `iadd3_x_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `iadd3_x_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd3_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd3_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd3_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `iadd3_x_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `iadd3_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `iadd3_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd3_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-Rb) |
| `iadd3_x_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `iadd3_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd3_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd3_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `iadd3_x_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `iadd3_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `iadd3_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd3_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `iadd3_x_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invURb) |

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
