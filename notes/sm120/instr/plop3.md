# PLOP3 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`PLOP3` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x21d`, `0x21e`, `0x21f`, `0x81c`, `0x1c1d`, `0x1c1e`, `0x1c1f`, **18 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Predicate three-input logic — the `LOP3` of the predicate file.**  An 8-bit LUT produces
`Pu`; the 2-out classes add a second 8-bit LUT (`vimm8`) for `Pv`.  The three inputs are
predicates (`Pp`, `Pq`, `Pr`, each invertible with `!`) or, in the `1reg`/`2reg`/`3reg`
classes, register **sign bits** (`/sign_a`, `/sign_b`, `/sign_c` take bit 31).  The named-op
alternates use the `PLOP_OP_NOREG` table instead — `AND`=32768, `XOR`=38400, `SEL`=51712,
`OR`=65024 — in the 16-bit `lop` field at [76:72]+[66:64]+[23:16]; `1out`/`lut_*` have no `Pv`.

The dumped sm120 form has 18 CLASS over `0x81c` (0-register, 1 or 2 out), `0x21d`/`0x21e`/
`0x21f` (1/2/3 register sources) and `0x1c1d`/`0x1c1e`/`0x1c1f` (uniform-register source).
The sm_90 const-bank shapes are gone — the dropped encodings include `0xa1d`, `0xa1e`, `0xa1f`
and the `0x1a1f` RCxR form (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `PLOP3` on ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — predicate-output timings: gap 2 into the ALU-Heavy `P2R` predicate-file
  read, 3 fine / 4 coarse into an ALU-Lite selector (`SEL ..., P0`), 7 fine / 12 coarse into
  an instruction guard or a CBU branch
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **RTX 5090** — sustained dependency: a `PLOP3` → `PLOP3` recurrence (bit-exact `P0 <- !P0`)
  is silently wrong at nominal gap 1–3 and correct from gap 4 on, extrapolating to
  **4.03 clocks** at B=63/127 — the same as the ordinary fixed GPR recurrence.  The isolated
  `PLOP3 -> P2R` t+2 is an earlier phase-specific loopback, not this number
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § Predicate
  持续 issue-to-use).
- **RTX 5090** — as a guard producer it splits by consumer: `PLOP3 -> @P0 IADD` (ALU Lite),
  `@P0 IADD3` (ALU Heavy), `@P0 FADD` (FMA Lite) and `@P0 HADD2` are first correct at nominal
  gap 5, while `@P0 IMAD` (FMA Heavy) and the source-less `@P0 MOV32I` need gap 12 — so
  "instruction guard = 12" holds only for the source-less / FMA-Heavy consumers
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § Predicate
  持续 issue-to-use).
- **sm_90 (CUDA 13.1, `plop3_test.cu`)** — the 0-register 2-output LUT shape is what real code
  uses: `PLOP3.LUT P1, PT, P1, P2, PT, 0xa8, 0x0` encodes as `0x000000000000781c` /
  `0x000fda0000f25570` ([`sm90/instr/plop3.md`](../../sm90/instr/plop3.md) § Verified
  encodings).
- **Not measured**: the 1/2/3-register sign-bit classes and the `uniform` alternates — only
  the `0xa8` form was seen ([`sm90/instr/plop3.md`](../../sm90/instr/plop3.md) § Semantics).

## sm_90 ↔ sm_120

Present in both dumps: **30** sm_90 CLASS variant(s) vs **18** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR`, `RCxR`.

sm_90-only encodings: `0x1a1d`, `0x1a1e`, `0x1a1f`, `0xa1d`, `0xa1e`, `0xa1f`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/plop3.md`](../../sm90/instr/plop3.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | mentions `PLOP3` 11× |
| architecture note | [`fixed_pipeline_latency_handoff_zh.md`](../fixed_pipeline_latency_handoff_zh.md) | mentions `PLOP3` 6× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `PLOP3` 5× |
| test / probe | [`tests/plop3_test.cu`](../../../tests/plop3_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_alu_throughput.py`](../../../tests/asm_construct/probe_scalar_alu_throughput.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `plop3_1out_` *(ALT)* | `0x81c` | `[/lop] :Pu [!]:Pp [!]:Pq [!]:Pr` |
| `plop3_1out_uniform_` *(ALT)* | `0x81c` | `[/lop] :Pu [!]:Pp [!]:Pq [!]:UPr` |
| `plop3_lut_1out_` *(ALT)* | `0x81c` | `[/lut] :Pu [!]:Pp [!]:Pq [!]:Pr *:uimm8` |
| `plop3_lut_1out_1reg__RRR` *(ALT)* | `0x21d` | `[/lut] :Pu [!]:Pp :Rb [/sign_b] [!]:Pr *:uimm8` |
| `plop3_lut_1out_1reg__RUR` *(ALT)* | `0x1c1d` | `[/lut] :Pu [!]:Pp :URb [/sign_b] [!]:Pr *:uimm8` |
| `plop3_lut_1out_2reg__RRR` *(ALT)* | `0x21e` | `[/lut] :Pu [!]:Pp :Rb [/sign_b] :Rc [/sign_c] *:uimm8` |
| `plop3_lut_1out_2reg__RUR` *(ALT)* | `0x1c1e` | `[/lut] :Pu [!]:Pp :URb [/sign_b] :Rc [/sign_c] *:uimm8` |
| `plop3_lut_1out_3reg__RRR` *(ALT)* | `0x21f` | `[/lut] :Pu :Ra [/sign_a] :Rb [/sign_b] :Rc [/sign_c] *:uimm8` |
| `plop3_lut_1out_3reg__RUR` *(ALT)* | `0x1c1f` | `[/lut] :Pu :Ra [/sign_a] :URb [/sign_b] :Rc [/sign_c] *:uimm8` |
| `plop3_lut_1out_uniform_` *(ALT)* | `0x81c` | `[/lut] :Pu [!]:Pp [!]:Pq [!]:UPr *:uimm8` |
| `plop3_lut_2out_` | `0x81c` | `[/lut] :Pu :Pv [!]:Pp [!]:Pq [!]:Pr *:uimm8 *:vimm8` |
| `plop3_lut_2out_1reg__RRR` | `0x21d` | `[/lut] :Pu :Pv [!]:Pp :Rb [/sign_b] [!]:Pr *:uimm8 *:vimm8` |
| `plop3_lut_2out_1reg__RUR` | `0x1c1d` | `[/lut] :Pu :Pv [!]:Pp :URb [/sign_b] [!]:Pr *:uimm8 *:vimm8` |
| `plop3_lut_2out_2reg__RRR` | `0x21e` | `[/lut] :Pu :Pv [!]:Pp :Rb [/sign_b] :Rc [/sign_c] *:uimm8 *:vimm8` |
| `plop3_lut_2out_2reg__RUR` | `0x1c1e` | `[/lut] :Pu :Pv [!]:Pp :URb [/sign_b] :Rc [/sign_c] *:uimm8 *:vimm8` |
| `plop3_lut_2out_3reg__RRR` | `0x21f` | `[/lut] :Pu :Pv :Ra [/sign_a] :Rb [/sign_b] :Rc [/sign_c] *:uimm8 *:vimm8` |
| `plop3_lut_2out_3reg__RUR` | `0x1c1f` | `[/lut] :Pu :Pv :Ra [/sign_a] :URb [/sign_b] :Rc [/sign_c] *:uimm8 *:vimm8` |
| `plop3_lut_2out_uniform_` | `0x81c` | `[/lut] :Pu :Pv [!]:Pp [!]:Pq [!]:UPr *:uimm8 *:vimm8` |

## Properties

| property | value(s) |
|---|---|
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
| `SIDL_NAME` | ``SIDL_NAMES@PLOP3_0`, ``SIDL_NAMES@PLOP3_1_R`, ``SIDL_NAMES@PLOP3_1_URb`, ``SIDL_NAMES@PLOP3_2_R`, ``SIDL_NAMES@PLOP3_2_URb`, … (+2) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`plop3_1out_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [76:72]+[66:64]+[23:16] | `lop` | 16 | `lop` |
| [83:81] | `Pu` | 3 | `Pu` |
| [86:84] | `cop` | 3 | *7 |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [79:77] | `Pq` | 3 | `Pq` |
| [80:80] | `ftz` | 1 | Pq@not |
| [70:68] | `Pr` | 3 | `Pr` |
| [71:71] | `bval` | 1 | Pr@not |
| [67:67] | `UP` | 1 | 0 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `plop3_1out_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `plop3_1out_uniform_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `plop3_lut_1out_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `plop3_lut_1out_1reg__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `plop3_lut_1out_1reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `plop3_lut_1out_1reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_1out_1reg__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `plop3_lut_1out_1reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `plop3_lut_1out_2reg__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `plop3_lut_1out_2reg__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `plop3_lut_1out_2reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `plop3_lut_1out_2reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_1out_2reg__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `plop3_lut_1out_2reg__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `plop3_lut_1out_2reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `plop3_lut_1out_2reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_1out_3reg__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `plop3_lut_1out_3reg__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `plop3_lut_1out_3reg__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `plop3_lut_1out_3reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `plop3_lut_1out_3reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_1out_3reg__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `plop3_lut_1out_3reg__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `plop3_lut_1out_3reg__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `plop3_lut_1out_3reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `plop3_lut_1out_3reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_1out_uniform_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `plop3_lut_2out_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `plop3_lut_2out_1reg__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `plop3_lut_2out_1reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `plop3_lut_2out_1reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_2out_1reg__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `plop3_lut_2out_1reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `plop3_lut_2out_2reg__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `plop3_lut_2out_2reg__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `plop3_lut_2out_2reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `plop3_lut_2out_2reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_2out_2reg__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `plop3_lut_2out_2reg__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `plop3_lut_2out_2reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `plop3_lut_2out_2reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_2out_3reg__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `plop3_lut_2out_3reg__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `plop3_lut_2out_3reg__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `plop3_lut_2out_3reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `plop3_lut_2out_3reg__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_2out_3reg__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `plop3_lut_2out_3reg__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `plop3_lut_2out_3reg__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `plop3_lut_2out_3reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `plop3_lut_2out_3reg__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `plop3_lut_2out_uniform_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
