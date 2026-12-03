# SEL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`SEL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x207`, `0x407`, `0x607`, `0x807`, `0x1c07`, `0x1e07`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Predicate-driven register select:** `Rd = Pp ? Ra : Rb` — the SASS form of PTX `selp`.
`Pg` [14:12] / `Pg_not` [15] is the instruction guard; `Pp` [89:87] with `Pp@not` [90]
(dumped as `memdesc`) is the select condition, so a select can be both guarded and inverted
on its condition.  The second source is a register, a 32-bit immediate, or a uniform
register; `RZ` reads as 0.  Unlike `USEL` the destination is a GPR and the predicate is a
regular `Pp`, not a uniform one ([`sm90/instr/sel.md`](../../sm90/instr/sel.md)
§ Cross-comparison).

The dumped sm120 form has 6 CLASS and adds a **64-bit** select the sm_90 note does not carry:
`sel_64__RIR`, `sel_64__RRR` and `sel_64__RUR` take a `/size` modifier and require aligned
register pairs (`MISALIGNED_REG_ERROR` on `Rd`/`Ra`/`Rb`).  The 32-bit forms keep the sm_90
opcodes `0x207` (RRR), `0x807` (immediate) and `0x1c07` (uniform); the sm_90 const-bank
`0xa07`/`0x1a07` shapes are absent (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `SEL` on ALU Lite
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Lite).
- **RTX 5090** — ALU-Lite GPR producer at gap 2 on every tested edge — to an ALU-Lite `MOV`,
  to an ALU-Heavy `IADD3` and to an FMA-Lite `FADD` — i.e. `SEL` is in the fast class, unlike
  `MOV`/`IADD`/`IADD32I` on the ALU-Heavy edge
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — `SEL` is also a measured predicate-consumer point: an arithmetic predicate
  reaches the selector at 3 fine / 4 safe coarse, from both ALU-Lite
  (`FSETP`/`ISETP`) and ALU-Heavy (`IADD3.Pu`/`PSETP`/`PLOP3`) producers
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results,
  [`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **RTX 5090** — admission: register `IADD`/`MOV`/`SEL` are the ~3-credit ALU-Lite subclass
  alone (curve `47,49,51,54,58,62,...`, settling at +4 clocks/N from N=4), while `IADD32I`,
  `ISETP` and the minmax/compare forms sit in the five-credit group
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured**: the `_64_` select forms — no test or probe exercises them, and the sm_90
  note only discusses the 32-bit shapes.
- **RTX 5090 (GB202, sm_120)** — `SEL.64` verified on both `PT` and `!PT` paths (`0x1122334455667788` / `0xaabbccddeeff0011`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `RIR`, `RRR`, `RUR`.

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

Encodings/opcodes added on sm_120: `0x1e07`, `0x407`, `0x607`.

sm_90-only encodings: `0x1a07`, `0xa07`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/sel.md`](../../sm90/instr/sel.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) | mentions `SEL` 10× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `SEL` 7× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `SEL` 7× |
| decoder | [`tools/decode_p2r_r2p.py`](../../../tools/decode_p2r_r2p.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_select_lop3.py`](../../../tests/asm_construct/probe_select_lop3.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alu_to_imad_raw.py`](../../../tests/asm_construct/probe_alu_to_imad_raw.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `sel_64__RIR` | `0x407` | `[/size] :Rd :Ra *:Sb [!]:Pp` |
| `sel_64__RRR` | `0x607` | `[/size] :Rd :Ra :Rb [!]:Pp` |
| `sel_64__RUR` | `0x1e07` | `[/size] :Rd :Ra :URb [!]:Pp` |
| `sel__RRR_RRR` | `0x207` | `:Rd :Ra :Rb [!]:Pp` |
| `sel__RUR_RUR` | `0x1c07` | `:Rd :Ra :URb [!]:Pp` |
| `sel__RuIR_RIR` | `0x807` | `:Rd :Ra *:Sb [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Ra_SIZE` | `32`, `64` |
| `ILABEL_Rb_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32`, `64` |
| `ISRC_B_SIZE` | `32`, `33`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0`, `2` |
| `SIDL_NAME` | ``SIDL_NAMES@SEL64_Imm`, ``SIDL_NAMES@SEL64_Rb`, ``SIDL_NAMES@SEL64_URb`, ``SIDL_NAMES@SEL_Imm`, ``SIDL_NAMES@SEL_Rb`, … (+1) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`sel_64__RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [64:32] | `Sb` | 33 | `Sb` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `sel_64__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sel_64__RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `sel_64__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sel_64__RIR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `sel_64__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `sel_64__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `sel_64__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sel_64__RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `sel_64__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sel_64__RRR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `sel_64__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `sel_64__RRR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `sel_64__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `sel_64__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `sel_64__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sel_64__RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `sel_64__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sel_64__RUR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `sel_64__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `sel_64__RUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `sel_64__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `sel_64__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `sel__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sel__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sel__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `sel__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `sel__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `sel__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sel__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sel__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `sel__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `sel__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `sel__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sel__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sel__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `sel__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
