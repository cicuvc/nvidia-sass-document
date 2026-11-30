# ISCADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`ISCADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x211`, `0x811`, `0x1c11`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Scaled add (address arithmetic):** `Rd = (Ra << scaleU5) + Rb` — only the `Ra` term is
scaled, by the 5-bit `scaleU5` field at [79:75]; both sources take a `-` negate.  The dump's
SIDL names are the `LEA_Rb_Rc` / `LEA_Imm_Rc` / `LEA_URb_Rc` family, i.e. the
`base + (index << shift)` form.  The third operand slot is the predicate `Pu`; the sm_120
probes always pass `PT` there, and no measurement of its carry semantics exists.

The sm_120 dump keeps 3 CLASS — immediate (`RIR`), register (`RRR`) and uniform-register
(`RUR`) — and drops the sm_90 const-bank shapes (`RCR`, `RCxR`); it is 32-bit only and has no
`.X` carry-chain variant, and `scaleU5` is an explicit operand in every form (*sm_90 ↔ sm_120*
below).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — dynamic leaf is **ALU Heavy**: 128 instances of `ISCADD`
  increment `smsp__inst_executed_pipe_aluheavy`, the same leaf as `IADD3`, `LEA` and the packed
  conversions ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured
  catalog).
- **RTX 5090** — every tested ALU-Heavy GPR producer reaches an `IADD3` consumer at **gap 2**,
  and `ISCADD` is in the normal crossing class for the other leaves: 3 fine / **4 safe coarse**
  to an ALU-Lite consumer and 3 fine / **4 safe coarse** to an FMA-Lite `FADD`
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the same probe case corroborates the arithmetic: `ISCADD R40, PT, R24, R27,
  0x2` with `R24 = 0` passes `R27`'s `0x3f800000` through unscaled, and the `ISCADD32I` twin
  (`R24 = 0x0fe00000`, `Sb = 0x1`, scale `0x2`) is only "fresh" when the result is
  `0x3F800001`, i.e. `(Ra << scale) + Sb`
  ([`../../../tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py)).
- **RTX 5090** — admission: `IADD3`, `LOP3` and `SHF` mutually expose the ≈2-clock simple-INT
  domain; `ISCADD` is not named as a member of that low-RF class, so its own floor is unmeasured
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Refined family sharing).
- **Not measured on the sm_120 part**: there is no sustained issue-to-use chain for `ISCADD`
  (the sweep covered `IADD`, `IADD3`, `FADD`, `FFMA`, `IMAD`, `HADD2`), and the zh note lists
  "ALU Heavy result sub-classes beyond `IADD3`" as still to do
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 下一步).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `(Ra << N) + Rb` with `Pu` carrying low-32 addition overflow only ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a11`, `0xa11`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/iscadd.md`](../../sm90/instr/iscadd.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) | mentions `ISCADD` 3× |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `ISCADD` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `ISCADD` 3× |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_latency_phase.py`](../../../tests/asm_construct/probe_sm100_latency_phase.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `iscadd_imm__RIR_RIR` *(ALT)* | `0x811` | `:Rd :Pu [-] :Ra *:Sb *:scaleU5` |
| `iscadd_noimm__RRR_RRR` *(ALT)* | `0x211` | `:Rd :Pu [-] :Ra [-] :Rb *:scaleU5` |
| `iscadd_noimm__RUR_RUR` *(ALT)* | `0x1c11` | `:Rd :Pu [-] :Ra [-] :URb *:scaleU5` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@LEA_Imm_Rc`, ``SIDL_NAMES@LEA_Rb_Rc`, ``SIDL_NAMES@LEA_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`iscadd_imm__RIR_RIR`); the other CLASSes differ in their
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
| `iscadd_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iscadd_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iscadd_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iscadd_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iscadd_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iscadd_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iscadd_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `iscadd_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `iscadd_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iscadd_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-Rb) |
| `iscadd_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nB) |
| `iscadd_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `iscadd_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `iscadd_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `iscadd_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `iscadd_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `iscadd_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `iscadd_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `ISCADD` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/iscadd.md`](../../sm90/instr/iscadd.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
