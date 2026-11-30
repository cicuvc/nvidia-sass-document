# IADD32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IADD32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x835`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Immediate-form two-input integer add:** `Rd = (±Ra) + Sb`, where `Sb` is a 32-bit signed
immediate occupying the `Ra_offset` field [63:32]; the carry of the sum leaves in `Pu` (`PT`
discards it).  `Ra` takes a `-` negate, and the `.X` CLASS replaces it with the ones-complement
`[~]` plus the `Pp`/`Pq` predicate carry chain
([`sm90/instr/iadd32i.md`](../../sm90/instr/iadd32i.md) § Variants).

There is no register, uniform or const-bank source at all: both CLASSes of the sm_120 dump are
immediate (`RsIR`, `RIR`) — the register form is `IADD` and the three-input form `IADD3`.  The
two operand shapes and the immediate-only surface are the same as in the sm_90 dump, so an
sm_90-based decoder transfers its operand model but not its opcode table (*sm_90 ↔ sm_120*
below).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IADD32I` is dynamically **ALU Lite**: 128 instances of it
  increment `smsp__inst_executed_pipe_fmaheavy_subpipe_alulite`, while the three-input `IADD3`
  increments `aluheavy` ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md)
  § Measured catalog).
- **RTX 5090** — GPR bypass rows are identical to `IADD`'s: 2 to an ALU-Lite `MOV` and to an
  FMA-Lite `FADD` consumer, 3 fine / **4 safe coarse** to an ALU-Heavy `IADD3` consumer, with
  gap 1 reading the old destination ([`alulite_latency.md`](../alulite_latency.md) § GPR
  results).
- **RTX 5090** — the same underscheduled `IADD32I -> IADD3` edge exposes the addend `Ra`
  (`0x3f7fffff`) rather than the old destination (`0x40000000`) or the sum (`0x3f800000`)
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — its `Pu` carry is indistinguishable from `FSETP`/`ISETP` and the `IADD` carry:
  3 fine / **4 coarse** to a selector operand or `P2R`, 7 fine / **12 coarse** to an effective
  guard or a CBU branch ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **RTX 5090** — admission splits it from the register add despite the same NCU leaf:
  `IADD32I` is in the 5-credit group, and `IADD32I + FMA Heavy` follows the shallow
  ≈5-credit curve instead of register `IADD`'s deep ≈12 boundary
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths, § Mixed-leaf
  matrix).
- **Not measured on the sm_120 part**: no sustained issue-to-use chain of its own (that sweep
  used register `IADD`) and no `.X` carry-in measurement.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `IADD32I` with `Pu` carry-out (`0xFFFFFF80 + 0x100 → 0x80, Pu = 1`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Encodings/opcodes added on sm_120: `0x835`.

sm_90-only encodings: `0x810`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/iadd32i.md`](../../sm90/instr/iadd32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`alulite_latency.md`](../alulite_latency.md) | mentions `IADD32I` 5× |
| architecture note | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | mentions `IADD32I` 5× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `IADD32I` 3× |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_hi_ra_issue_to_use.py`](../../../tests/asm_construct/probe_fixed_hi_ra_issue_to_use.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_issue_to_use.py`](../../../tests/asm_construct/probe_fixed_issue_to_use.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_pred_guard_issue_to_use.py`](../../../tests/asm_construct/probe_fixed_pred_guard_issue_to_use.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `iadd32i_imm__RsIR_RIR` *(ALT)* | `0x835` | `:Rd :Pu [-] :Ra *:Sb` |
| `iadd32i_x_imm__RIR_RIR` *(ALT)* | `0x835` | `[/X] :Rd :Pu [~] :Ra *:Sb [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@IADD_Imm` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`iadd32i_imm__RsIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | 0 |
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
| `iadd32i_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd32i_imm__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd32i_imm__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd32i_imm__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iadd32i_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iadd32i_x_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iadd32i_x_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iadd32i_x_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `IADD32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/iadd32i.md`](../../sm90/instr/iadd32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
