# PRMT — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`PRMT` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x216`, `0x416`, `0x816`, `0x1c16`, `0x1e16`, **5 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Byte permute / element-width convert.**  A 16-bit `IDX` selector steers the four destination
bytes, LSB-first: `c[3:0]` → `d.b0` … `c[15:12]` → `d.b3`.  Nibble 0–7 copies source byte *n*;
nibble 8–15 sign-extends byte *(n-8)* — the output byte becomes `0xFF` if that source byte's bit
7 is set, else `0x00`.  The specialized modes `F4E`/`B4E`/`RC8`/`ECL`/`ECR`/`RC16` instead take
all four selectors from `c[1:0]` and pick a fixed 4-row source pattern.  `pmode` [74:72] holds
the mode (the sm_120 dump names only the default `IDX`) and the dump pins `dst_wr_sb` to 7:
`INST_TYPE_COUPLED_MATH` with no scoreboard of its own.

The sm_120 dump carries 5 CLASS — `RRR` `0x216`, `RRuI` `0x416`, `RuIR` `0x816`, `RUR`
`0x1c16`, `RRU` `0x1e16` — so the sm_90 const-bank shapes (`RRC`, `RRCx`, `RCR`, `RCxR`) are
gone; the immediate is the *selector* in `RuIR` and source B in `RRuI`
([`sm90/instr/prmt.md`](../../sm90/instr/prmt.md) § Variant overview, § Verified:
silicon-verified semantics + operand-order correction (SM120)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — silicon corrects the spec-derived operand order: the third
  operand (or immediate) is the **selector**, the fourth is source B, and 34 cases pass the
  nibble/sign-extension semantics ([`sm90/instr/prmt.md`](../../sm90/instr/prmt.md) § Verified:
  silicon-verified semantics + operand-order correction (SM120),
  [`../../../tests/asm_construct/test_prmt.py`](../../../tests/asm_construct/test_prmt.py)).
- **RTX 5090** — all four `c[1:0]` rows of every specialized mode pass, i.e. the four output
  bytes really share one selector (same section).
- **RTX 5090** — `PRMT` → `STG.E` back-to-back needs **stall 0**: no NOP, correct at every
  stall 0..15; stall 16 is an illegal `batch_t`/`usched_info` combination, rejected at
  assemble time.  The stall field gates the inputs (`req`), not the output gap, and the store
  still needs its own descriptor/address scoreboard
  ([`sm90/instr/prmt.md`](../../sm90/instr/prmt.md) § PRMT -> STG back-to-back: minimum
  stall = 0).
- **RTX 5090** — dynamic leaf is **ALU Heavy**: 128 instances add 128 ALU-Heavy operations and
  no ALU-Lite ones ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured
  catalog, [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Heavy/Lite
  leaf-pipe discrimination).
- **RTX 5090** — bypass: an ALU-Heavy `IADD3` consumer sees it at **gap 2**, an ALU-Lite
  consumer at 3 fine / **4 safe coarse**, an FMA-Lite `FADD` consumer at **gap 2**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **Not measured on the sm_120 part**: the const-bank shapes (absent from the dump) and any
  sustained PRMT-to-PRMT issue-to-use recurrence.
- **RTX 5090 (GB202, sm_120)** — all seven permute modes (`IDX`, `F4E`, `B4E`, `RC8`, `ECL`, `ECR`, `RC16`) verified on silicon ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **9** sm_90 CLASS variant(s) vs **5** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`, `RRC_RRC`, `RRCx_RRCx`.

sm_90-only encodings: `0x1616`, `0x1a16`, `0x616`, `0xa16`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/prmt.md`](../../sm90/instr/prmt.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings, § Empirical notes, § Verified: silicon-verified semantics + operand-order correction (SM120) — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) | mentions `PRMT` 4× |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `PRMT` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `PRMT` 3× |
| test / probe | [`tests/asm_construct/test_prmt.py`](../../../tests/asm_construct/test_prmt.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `prmt__RRR_RRR` | `0x216` | `/PMode("IDX"):pmode :Rd :Ra :Rb :Rc` |
| `prmt__RRU_RRU` | `0x1e16` | `/PMode("IDX"):pmode :Rd :Ra :Rb :URc` |
| `prmt__RRuI_RRI` | `0x416` | `/PMode("IDX"):pmode :Rd :Ra :Rb *:Sc` |
| `prmt__RUR_RUR` | `0x1c16` | `/PMode("IDX"):pmode :Rd :Ra :URb :Rc` |
| `prmt__RuIR_RIR` | `0x816` | `/PMode("IDX"):pmode :Rd :Ra *:Sb :Rc` |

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
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@PRMT_Imm_Rc`, ``SIDL_NAMES@PRMT_Rb_Imm`, ``SIDL_NAMES@PRMT_Rb_Rc`, ``SIDL_NAMES@PRMT_Rb_URc`, ``SIDL_NAMES@PRMT_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`prmt__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [74:72] | `pmode` | 3 | `pmode` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_7(batch_t,usched_info,reuse_src_a,reuse_src_b,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `prmt__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid pmode field value |
| `prmt__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `prmt__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `prmt__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `prmt__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `prmt__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `prmt__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `prmt__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid pmode field value |
| `prmt__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `prmt__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `prmt__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `prmt__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `prmt__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `prmt__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `prmt__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid pmode field value |
| `prmt__RRuI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `prmt__RRuI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `prmt__RRuI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `prmt__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `prmt__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `prmt__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid pmode field value |
| `prmt__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `prmt__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `prmt__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `prmt__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `prmt__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `prmt__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `prmt__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid pmode field value |
| `prmt__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `prmt__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `prmt__RuIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `prmt__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `prmt__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
