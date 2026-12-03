# ISCADD32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`ISCADD32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x811`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Scaled add with an immediate addend:** `Rd = (Ra << scaleU5) + Sb`, where `Sb` is a 32-bit
signed immediate in the `Ra_offset` field [63:32] and `scaleU5` sits at [79:75]; only `Ra` is
scaled and it takes a `-` negate.  The third operand slot is the predicate `Pu`, which the
sm_120 probe always passes as `PT`, so its carry meaning is unmeasured here.  Functionally this
is the immediate twin of `ISCADD` (`ISCADD` takes `Rb` in that slot).

The dump shape is identical in the sm_90 and sm_120 dumps — one CLASS, immediate only (`RIR`) —
so the sm_90-side encoding discussion applies unchanged; there is no `.X` carry-chain variant
and no const-bank form (*sm_90 ↔ sm_120* below).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — dynamic leaf is **ALU Heavy**: 128 instances increment
  `smsp__inst_executed_pipe_aluheavy`, the same leaf as `ISCADD` and `IADD3`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — `ISCADD32I` is in the normal ALU-Heavy crossing class: 3 fine / **4 safe
  coarse** to an ALU-Lite consumer and to an FMA-Lite `FADD`, while a same-leaf `IADD3`
  consumer sees it at **gap 2** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result
  matrix).
- **RTX 5090** — the probe case pins the arithmetic: `R24 = 0x0fe00000`, `Sb = 0x1`, scale
  `0x2` is treated as finished only at `0x3F800001`, i.e. `(Ra << scale) + Sb`
  ([`../../../tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py)).
- **Not measured on the sm_120 part**: no sustained issue-to-use chain, no admission-depth or
  same-subcore-conflict entry of its own — the ALU-Heavy sweeps name `IADD3` as the
  representative and leave the other Heavy result sub-classes to do
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 下一步).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `(Ra << N) + imm32` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/iscadd32i.md`](../../sm90/instr/iscadd32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `ISCADD32I` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `ISCADD32I` 3× |
| architecture note | [`sm100/instr/iscadd32i.md`](../../sm100/instr/iscadd32i.md) | mentions `ISCADD32I` 2× |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `iscadd32i__RIR_RIR` *(ALT)* | `0x811` | `:Rd :Pu [-] :Ra *:Sb *:scaleU5` |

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
| `SIDL_NAME` | ``SIDL_NAMES@LEA_Imm_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`iscadd32i__RIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | 0 |
| [74:74] | `watch` | 1 | 0 |
| [73:73] | `sz` | 1 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | `Pu` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | *255 |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [79:75] | `scaleU5` | 5 | `scaleU5` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `iscadd32i__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iscadd32i__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iscadd32i__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iscadd32i__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `ISCADD32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/iscadd32i.md`](../../sm90/instr/iscadd32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
