# LOP3 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`LOP3` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x212`, `0x812`, `0x1c12`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Three-input arbitrary boolean function:** `Rd = LUT(Ra, Rb, Rc)`, bitwise, where the 8-bit
`imm8` [79:72] is the truth table — bit `i` is the result for `A = i>>2`, `B = (i>>1)&1`,
`C = i&1`.  Common tables, evaluated on the printed operand order: `0x80` AND, `0xFE` OR,
`0x96` XOR, `0xC0` (`A & B`, `Rc = RZ`), `0x0C` (`~A & B`; `A & ~B` is `0x30`), `0x33`
(`~B`), `0x55` (`~C`), `0xB8` (`B ? C : A`), `0xCA` (`A ? B : C`), `0xE8` majority, `0xF8`
merge.  ptxas swaps the two register sources to reuse a table — PTX `a & ~b` becomes
`LOP3.LUT Rd, Rb, Ra, RZ, 0x0c` — so a table value read against PTX operand order misleads
([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § Common LUT values, § History).  The
named-op alternates (`.AND`/`.OR`/`.XOR`/`.PASS_B`) pin the same field, and `[~]` inverts
single sources.

`Pu` is a pure output: `pop` [80] (dumped as `ftz`) selects `POR` or `PAND` of `(Rd != 0)`
with the `Pp` input.  The previous `Pu` is **not** accumulated — chaining is done by feeding
one `LOP3`'s `Pu` into the next instruction's `Pp`.

The dumped sm120 form has 12 CLASS over `0x212` (register), `0x1c12` (uniform) and `0x812`
(32-bit immediate second source), each in a LUT flavour and a named-op flavour, plus an
`optionalPp` alternate over each.  The sm_90 const-bank `0xa12`/`0x1a12` shapes are absent
(see *sm_90 ↔ sm_120*).  `LOP`/`LOP32I` are the two-input members of the family and `PLOP3`
is the predicate twin.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the LUT model is checked in silicon: nine tables (`0x80`,
  `0xFE`, `0x96`, `0xE8`, `0xCA`, `0xC0`, `0x0C`, `0x33`, `0x55`) with `A = 0x0F`, `B = 0x33`,
  `C = 0x55`, the named ops `.AND/.OR/.XOR/.PASS_B`, and the immediate (`RuIR`) form, all
  compared against the `(A<<2)|(B<<1)|C` bitwise model
  ([`test_lop3.py`](../../../tests/asm_construct/test_lop3.py)).
- **Toolchain (ptxas 13.4, sm_120)** — the index convention is confirmed from the lowering of
  known boolean functions: `A & B → 0xC0`, `~A & B → 0x0C` (with ptxas swapping the sources
  for `A & ~B`), `A & (B|C) → 0xE0`, `A | (B&C) → 0xF8`, `A ^ (B|C) → 0x1E`, `~A → 0x33`
  with `A` in the second slot, majority `→ 0xE8`
  ([`../../../tools/probes/lut3_index_probe.py`](../../../tools/probes/lut3_index_probe.py)).
  Before the 2026-10 correction the `sm90/instr/lop3.md` table labelled `0x0C`, `0xE0` and
  `0x55` with the PTX operand order ([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § History).
- **RTX 5090** — `Pu = (Rd != 0) POR|PAND Pp` was confirmed with both `Pp` values and with
  `Rd != 0` and `Rd == 0`; the old value of `Pu` is not part of the result
  ([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § Pu,
  [`test_lop3.py`](../../../tests/asm_construct/test_lop3.py)).
- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `LOP3` on ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — ALU-Heavy producer timings: gap 2 to an ALU-Heavy consumer (`IADD3`), 3 fine
  / 4 safe coarse to an ALU-Lite consumer, gap 2 to an FMA-Lite consumer
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the LUT bit order above is `LOP3`'s; do not carry it to the uniform twin.
  `ULOP3` indexes its table as `(c, b, a)` — `a` and `c` swapped, verified against 15 LUT
  values ([`test_ulop3.py`](../../../tests/asm_construct/test_ulop3.py) header).

## sm_90 ↔ sm_120

Present in both dumps: **20** sm_90 CLASS variant(s) vs **12** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a12`, `0xa12`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) | the mnemonic's authoritative measured-behaviour note; sections: § Empirical confirmation (sm_90, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) | mentions `LOP3` 25× |
| architecture note | [`sm100/instr/ugetnextworkid.md`](../../sm100/instr/ugetnextworkid.md) | mentions `LOP3` 5× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `LOP3` 5× |
| test / probe | [`tests/asm_construct/probe_fsel_lop3_background.py`](../../../tests/asm_construct/probe_fsel_lop3_background.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_select_lop3.py`](../../../tests/asm_construct/probe_select_lop3.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_select_lop3_warps.py`](../../../tests/asm_construct/probe_select_lop3_warps.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_lop3.py`](../../../tests/asm_construct/test_lop3.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `lop3_imm__RIR_RIR` *(ALT)* | `0x812` | `[/lop] /LOP_POP("POR"):pop :Pu :Rd [~] :Ra *:Sb [~] :Rc [!]:Pp` |
| `lop3_imm_optionalPp__RIR_RIR` *(ALT)* | `0x812` | `[/lop] :Pu :Rd [~] :Ra *:Sb [~] :Rc` |
| `lop3_lut__RRR_RRR` | `0x212` | `[/lut] /LOP_POP("POR"):pop :Pu :Rd :Ra :Rb :Rc *:imm8 [!]:Pp` |
| `lop3_lut__RUR_RUR` | `0x1c12` | `[/lut] /LOP_POP("POR"):pop :Pu :Rd :Ra :URb :Rc *:imm8 [!]:Pp` |
| `lop3_lut__RuIR_RIR` | `0x812` | `[/lut] /LOP_POP("POR"):pop :Pu :Rd :Ra *:Sb :Rc *:imm8 [!]:Pp` |
| `lop3_lut_optionalPp__RRR_RRR` *(ALT)* | `0x212` | `[/lut] :Pu :Rd :Ra :Rb :Rc *:imm8` |
| `lop3_lut_optionalPp__RUR_RUR` *(ALT)* | `0x1c12` | `[/lut] :Pu :Rd :Ra :URb :Rc *:imm8` |
| `lop3_lut_optionalPp__RuIR_RIR` *(ALT)* | `0x812` | `[/lut] :Pu :Rd :Ra *:Sb :Rc *:imm8` |
| `lop3_noimm__RRR_RRR` *(ALT)* | `0x212` | `[/lop] /LOP_POP("POR"):pop :Pu :Rd [~] :Ra [~] :Rb [~] :Rc [!]:Pp` |
| `lop3_noimm__RUR_RUR` *(ALT)* | `0x1c12` | `[/lop] /LOP_POP("POR"):pop :Pu :Rd [~] :Ra [~] :URb [~] :Rc [!]:Pp` |
| `lop3_noimm_optionalPp__RRR_RRR` *(ALT)* | `0x212` | `[/lop] :Pu :Rd [~] :Ra [~] :Rb [~] :Rc` |
| `lop3_noimm_optionalPp__RUR_RUR` *(ALT)* | `0x1c12` | `[/lop] :Pu :Rd [~] :Ra [~] :URb [~] :Rc` |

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
| `SIDL_NAME` | ``SIDL_NAMES@LOP3_Imm`, ``SIDL_NAMES@LOP3_Rb`, ``SIDL_NAMES@LOP3_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`lop3_imm__RIR_RIR`); the other CLASSes differ in their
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
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |
| [79:72] | `imm8` | 8 | TABLES_op_1(lop,Ra@invert,Rc@invert) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `lop3_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_imm__RIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lop3_imm__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_imm_optionalPp__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_imm_optionalPp__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_imm_optionalPp__RIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_imm_optionalPp__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lop3_imm_optionalPp__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_lut__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_lut__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_lut__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lop3_lut__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_lut__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `lop3_lut__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_lut__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_lut__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_lut__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lop3_lut__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_lut__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lop3_lut__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_lut__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_lut__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_lut__RuIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_lut__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lop3_lut__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_lut_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_lut_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_lut_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lop3_lut_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_lut_optionalPp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `lop3_lut_optionalPp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_lut_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_lut_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_lut_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lop3_lut_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_lut_optionalPp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lop3_lut_optionalPp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_lut_optionalPp__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_lut_optionalPp__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_lut_optionalPp__RuIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_lut_optionalPp__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lop3_lut_optionalPp__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lop3_noimm__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `lop3_noimm__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_noimm__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lop3_noimm__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lop3_noimm__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_noimm_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_noimm_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_noimm_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `lop3_noimm_optionalPp__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_noimm_optionalPp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `lop3_noimm_optionalPp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `lop3_noimm_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lop3_noimm_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `lop3_noimm_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `lop3_noimm_optionalPp__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `lop3_noimm_optionalPp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `lop3_noimm_optionalPp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
