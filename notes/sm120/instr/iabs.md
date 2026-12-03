# IABS — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IABS` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x213`, `0x813`, `0x1c13`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**32-bit integer absolute value:** `Rd = |Rb|` in two's complement, so `INT_MIN` wraps to
itself; the operation is strictly 32-bit with no saturation, no format and no size modifier, and
no predicate output.  64-bit `llabs` does not use it — ptxas lowers that to an `IADD3`-based
negate plus select ([`sm90/instr/iabs.md`](../../sm90/instr/iabs.md) § Semantics).

The sm_120 dump carries 3 CLASS — register (`RRR`), signed immediate (`RsIR`) and
uniform-register (`RUR`) — and drops the sm_90 const-bank shapes (`RCR`, `RCxR`); ptxas emits
only the `RRR` spelling and loads a constant or uniform source into a GPR first (*sm_90 ↔
sm_120* below).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `tests/asm_construct/test_iabs.py` verifies 11 cases across
  all three source forms: `Rd = |Rb|` with `INT_MIN` wrapping to itself, `INT_MIN+1` giving
  `0x7FFFFFFF`, `0xDEADBEEF` giving `0x21524111`, and the immediate forms agreeing with the
  register form ([`sm90/instr/iabs.md`](../../sm90/instr/iabs.md) § Verified: RUR form
  silicon-verified (SM120),
  [`../../../tests/asm_construct/test_iabs.py`](../../../tests/asm_construct/test_iabs.py)).
- **RTX 5090** — dynamic leaf is **ALU Heavy**: 128 instances increment
  `smsp__inst_executed_pipe_aluheavy`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — `IABS` is one of three narrow/unary ALU-Heavy classes (`IABS`, `I2I`, `I2IP`)
  that reach an ALU-Lite consumer through an early path at **gap 2**, while the normal ALU-Heavy
  crossing needs 3 fine / **4 safe coarse**; a same-leaf `IADD3` consumer still sees it at
  **gap 2** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — two hand-assembler hazards from the same run: loading the uniform source into
  `UR5` corrupts the `LDCU.64 {UR4,UR5}` cache descriptor high half and every `desc[…]` access
  then faults `715`, and `LDCU` is variable-latency so the consuming `IABS` must wait its write
  scoreboard (`req={2}` when the `LDCU` used `wr=2`) or it reads stale data
  ([`sm90/instr/iabs.md`](../../sm90/instr/iabs.md) § Verified: RUR form silicon-verified
  (SM120)).
- **Not measured on the sm_120 part**: no sustained issue-to-use chain and no self-conflict
  stream of its own — the ALU-Heavy sweeps use `IADD3` as the representative and leave the other
  Heavy result sub-classes to do
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 下一步).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_C`, `RCxR_Cx`.

sm_90-only encodings: `0x1a13`, `0xa13`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/iabs.md`](../../sm90/instr/iabs.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified), § Verified encodings (sm_90, CUDA 13.1), § Verified: RUR form silicon-verified (SM120) — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `IABS` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `IABS` 3× |
| architecture note | [`sm90/arch/div.md`](../../sm90/arch/div.md) | mentions `IABS` 3× |
| decoder | [`tools/decode_iabs.py`](../../../tools/decode_iabs.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_iabs.py`](../../../tests/asm_construct/test_iabs.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `iabs__RRR_R` | `0x213` | `:Rd :Rb` |
| `iabs__RUR_UR` | `0x1c13` | `:Rd :URb` |
| `iabs__RsIR_I` | `0x813` | `:Rd *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@IABS_Imm`, ``SIDL_NAMES@IABS_Rb`, ``SIDL_NAMES@IABS_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`iabs__RRR_R`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `Rd` |
| [39:32] | `Rb` | 8 | `Rb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_3(batch_t,usched_info,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `iabs__RRR_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iabs__RRR_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `iabs__RRR_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `iabs__RRR_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iabs__RUR_UR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iabs__RUR_UR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `iabs__RUR_UR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `iabs__RsIR_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iabs__RsIR_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
