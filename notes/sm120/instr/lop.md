# LOP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`LOP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x212`, `0x812`, `0x1c12`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Two-input bitwise logic on the `lop3` opcode family:** `Rd = op(Ra, Sb|Rb)` with a named
function from the `LOP` enum — `AND`=0, `OR`=1, `XOR`=2, `PASS_B`=3.  Both source ports carry
the `[~]` invert marker in the FORMAT, and the op plus the `Ra` inversion are folded into the
8-bit `imm8` field [79:72] (`TABLES_op_3(lop, Ra@invert)`), so a `LOP` text form never spells
a LUT — that is what separates it from `LOP3`.

The optional `Pu`/`Pp` pair is the same one `LOP3` carries: `pop` [80] selects `POR`
(`Pu = (Rd != 0) | Pp`, value 0) or `PAND` (`Pu = (Rd != 0) & Pp`, value 1).  The sm_120 dump
labels that bit `ftz` (`source: pop`), so it is not flush-to-zero.  `IDEST_SIZE` is 32 and
there is no second destination.

The dumped sm120 form has 6 CLASS: immediate `0x812`, register `0x212` and uniform `0x1c12`,
each with an `optionalPp` alternate; the sm_90 const-bank `0xa12` (RCR) and `0x1a12` (RCxR)
shapes are absent from the sm_120 dump (see *sm_90 ↔ sm_120*).  `LOP32I` is the immediate-only
mnemonic of the family, `LOP3` the one with the free LUT.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `LOP` on ALU Heavy, the same leaf as
  `LOP3`/`LOP32I`/`SHF` ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md)
  § ALU Heavy).
- **RTX 5090** — ALU-Heavy GPR producer: the result is visible to an ALU-Heavy consumer
  (`IADD3`) at gap 2, to an ALU-Lite consumer at 3 fine / 4 safe coarse, and to an FMA-Lite
  consumer at gap 2; gap 1 is stale or undefined
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the two-input `LOP` itself has no semantic battery: the fixed-pipe probes
  issue it with the predicate destination discarded (`LOP.XOR PT, R40, R24, R27`)
  ([`probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py)),
  so the `pop`/`Pu` behaviour quoted above is measured on `LOP3`, not here
  ([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § Pu).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a12`, `0xa12`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/lop.md`](../../sm90/instr/lop.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm75/instr/lop.md`](../../sm75/instr/lop.md) | mentions `LOP` 23× |
| architecture note | [`sm80/instr/lop.md`](../../sm80/instr/lop.md) | mentions `LOP` 23× |
| architecture note | [`sm89/instr/lop.md`](../../sm89/instr/lop.md) | mentions `LOP` 23× |
| decoder | [`tools/decode_ulop3.py`](../../../tools/decode_ulop3.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_ulop3.py`](../../../tests/asm_construct/test_ulop3.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `lop_imm_` *(ALT)* | `0x812` | `[/lop] /LOP_POP("POR"):pop :Pu :Rd [~] :Ra *:Sb [!]:Pp` |
| `lop_imm_optionalPp_` *(ALT)* | `0x812` | `[/lop] :Pu :Rd [~] :Ra *:Sb` |
| `lop_noimm__RRR_RRR` *(ALT)* | `0x212` | `[/lop] /LOP_POP("POR"):pop :Pu :Rd [~] :Ra [~] :Rb [!]:Pp` |
| `lop_noimm__RUR_RUR` *(ALT)* | `0x1c12` | `[/lop] /LOP_POP("POR"):pop :Pu :Rd [~] :Ra [~] :URb [!]:Pp` |
| `lop_noimm_optionalPp__RRR_RRR` *(ALT)* | `0x212` | `[/lop] :Pu :Rd [~] :Ra [~] :Rb` |
| `lop_noimm_optionalPp__RUR_RUR` *(ALT)* | `0x1c12` | `[/lop] :Pu :Rd [~] :Ra [~] :URb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@LOP3_Imm`, ``SIDL_NAMES@LOP3_Rb`, ``SIDL_NAMES@LOP3_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`lop_imm_`); the other CLASSes differ in their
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
| `lop_imm_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop_imm_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop_imm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lop_imm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop_imm_optionalPp_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop_imm_optionalPp_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop_imm_optionalPp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lop_imm_optionalPp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lop_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `lop_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lop_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lop_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop_noimm_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop_noimm_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop_noimm_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lop_noimm_optionalPp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `lop_noimm_optionalPp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop_noimm_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop_noimm_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop_noimm_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lop_noimm_optionalPp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `lop_noimm_optionalPp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `LOP` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/lop.md`](../../sm90/instr/lop.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
