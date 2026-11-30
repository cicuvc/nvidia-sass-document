# MOVM — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`MOVM` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `int_pipe`; opcode(s) `0x23a`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Warp-collective register transpose / reshape** — the register-to-register counterpart of
`LDSM` and the SASS implementation of PTX `movmatrix`.  All 32 threads participate: each
lane holds a fragment of the source matrix in `Ra` and receives a fragment of the
transposed/reshaped matrix in `Rd`.  There is no memory access and no address operand; the
whole instruction is `Rd`, `Ra` plus two modifier fields.

`sz` [77:75] (`LDSM_SZ`) selects `.16`, `.U4TO8`, `.S4TO8`, `.U2TO4` or `.S2TO4`, and
`mode` [79:78] (`MOVM_MODE`) selects `MT88` (one 32-bit register), `M832` or `M864` (two
registers, `Rd` even, `IDEST_SIZE` 64).  Only five combinations are legal — `MT88` with
`.16`, `M832` with `.U4TO8`/`.S4TO8`, `M864` with `.U2TO4`/`.S2TO4`; anything else raises
`ILLEGAL_INSTR_ENCODING_ERROR`, and `ISRC_A_SIZE` stays 32 even for the 64-bit destinations
**because the sub-byte forms double the element width during transpose**: `.U4TO8`/`.S4TO8`
zero-/sign-extend 8 × 4-bit elements (32 bits) into 8 × 8-bit elements (64 bits), and
`.U2TO4`/`.S2TO4` zero-/sign-extend 16 × 2-bit elements (32 bits) into 16 × 4-bit elements
(64 bits).  The sm_120 dump has one CLASS, opcode `0x23a`, with the same shape as the sm_90
dump ([`sm90/instr/movm.md`](../../sm90/instr/movm.md) § Modifiers, § Legal combos).

The dump lists `int_pipe` as its compute pipe but types it `INST_TYPE_DECOUPLED_RD_WR_SCBD`
with `VIRTUAL_QUEUE` `$VQ_AGU` and `MIN_WAIT_NEEDED` 1 — a variable-latency operation
carrying its own read/write scoreboards, not a fixed-latency `COUPLED_MATH` ALU op.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all five legal `sz`/`mode` combinations (`16.MT88`,
  `U4TO8.M832`, `S4TO8.M832`, `U2TO4.M864`, `S2TO4.M864`) execute cleanly on a 32-thread warp:
  `U4TO8` zero-extends nibbles into bytes (`0x00..0x0f`), `S4TO8` sign-extends them
  (`0xf8..0x07`), `U2TO4` zero-extends 2-bit values into nibbles (`0x0..0x3`), and `S2TO4`
  sign-extends them (`0xe/0xf/0x0/0x1`), confirming why `M832`/`M864` produce a 64-bit
  destination from a 32-bit source
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — `MOVM` is classified with the tensor instructions rather than as a fixed-latency
  scalar-math leaf, so its results are not part of the measured ALU-Heavy / ALU-Lite / FMA-Lite
  forwarding matrices ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope
  and method, [`aluheavy_latency.md`](../aluheavy_latency.md) § Covered instruction set).
- **Not measured on the sm_120 part** — `MOVM` latency/throughput.

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/movm.md`](../../sm90/instr/movm.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm100/instr/movm.md`](../../sm100/instr/movm.md) | mentions `MOVM` 2× |
| architecture note | [`sm103/instr/movm.md`](../../sm103/instr/movm.md) | mentions `MOVM` 2× |
| architecture note | [`sm107/instr/movm.md`](../../sm107/instr/movm.md) | mentions `MOVM` 2× |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `movm_` | `0x23a` | `[/sz] [/mode] :Rd :Ra` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32 + (((mode==`MOVM_MODE@M832))*32 + ((mode==`MOVM_MODE@M864))*32)` |
| `ILABEL_Ra_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `MASK_INSTR_PREDICATE` | `((sz == `MOVM_SZ@U4TO8)||(sz == `MOVM_SZ@S4TO8)||(sz == `MOVM_SZ@U2TO4)||(sz == `MOVM_SZ@S2TO4))` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_AGU` |

## Encoding

Bit map of the first layout (`movm_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:75] | `sz` | 3 | `sz` |
| [79:78] | `stride` | 2 | `mode` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `movm_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `movm_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `movm_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `movm_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `movm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `movm_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: 16) |
| `movm_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: 4to8_m816) |
| `movm_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: 2to4_m832) |
| `movm_` | `OOR_REG_ERROR` | Register is out of range |
| `movm_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `movm_` | `OOR_REG_ERROR` | Register is out of range |
| `movm_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |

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
