# LOP32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`LOP32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x812`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Immediate-form two-input bitwise logic:** `Rd = op(Ra, imm32)` with a named function from
the `LOP` enum (`AND`=0, `OR`=1, `XOR`=2, `PASS_B`=3) folded into the 8-bit `imm8` field
[79:72] from `TABLES_op_3(lop, Ra@invert)`; the 32-bit literal sits in [63:32].  Only `Ra`
carries the `[~]` invert marker — the immediate cannot be inverted — and there is no LUT
operand and no third source.

The optional `Pu`/`Pp` pair is `LOP3`'s: `pop` [80] (dumped as `ftz`, `source: pop`) selects
`POR` or `PAND` of `(Rd != 0)` with `Pp`.  `IDEST_SIZE` is 32.

The dumped sm120 form is `lop32i_` and `lop32i_optionalPp_` over the single opcode `0x812` —
2 CLASS, and this mnemonic's shapes/opcodes are **identical** in the sm_90 and sm_120 dumps
(see *sm_90 ↔ sm_120*), so the sm_90 description applies unchanged.  It is the `.32I`
spelling of `LOP`'s opcode, sharing `int_pipe` and the FXU matrix with `LOP`/`LOP3`
([`sm90/instr/lop32i.md`](../../sm90/instr/lop32i.md)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `LOP32I` on ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — ALU-Heavy producer: gap 2 to an ALU-Heavy consumer, but 3 fine / 4 safe
  coarse to **both** an ALU-Lite and an FMA-Lite consumer.  The immediate form is one of the
  producers that misses the gap-2 FMA-Lite path its register siblings `LOP`/`LOP3` have
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix / FMA-Lite consumer).
- **RTX 5090** — no semantic battery of its own: the fixed-pipe probes carry it as
  `LOP32I.XOR PT, R40, R24, 0x12345678`, predicate destination discarded
  ([`probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py)).
- **Not measured on the sm_120 part**: the `POR`/`PAND` `Pu` path of this form and the
  `optionalPp` alternate; the `Pu` behaviour quoted above is `LOP3`'s
  ([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § Pu).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `LOP32I.AND` with `Pu = (Rd != 0)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/lop32i.md`](../../sm90/instr/lop32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `LOP32I` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `LOP32I` 3× |
| architecture note | [`sm100/instr/lop32i.md`](../../sm100/instr/lop32i.md) | mentions `LOP32I` 2× |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `lop32i_` *(ALT)* | `0x812` | `[/lop] /LOP_POP("POR"):pop :Pu :Rd [~] :Ra *:Sb [!]:Pp` |
| `lop32i_optionalPp_` *(ALT)* | `0x812` | `[/lop] :Pu :Rd [~] :Ra *:Sb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@LOP3_Imm` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`lop32i_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `pop` |
| [83:81] | `Pu` | 3 | `Pu` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | *255 |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |
| [79:72] | `imm8` | 8 | TABLES_op_3(lop,Ra@invert) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `lop32i_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop32i_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lop32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop32i_optionalPp_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop32i_optionalPp_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop32i_optionalPp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lop32i_optionalPp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `LOP32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/lop32i.md`](../../sm90/instr/lop32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
