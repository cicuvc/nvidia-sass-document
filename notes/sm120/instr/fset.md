# FSET — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FSET` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x20a`, `0x80a`, `0x1c0a`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 compare written to a boolean register:** `Rd = (Ra FCMP Rb) BOP Pp`, where the single
`Pp` operand serves both roles — the compare writes it and the Bop reads it (`Pp=PT` discards
the write).  `FCMP` is the 16-value enum in `fcomp` [79:76]
(`F LT EQ LE GT NE GE NUM NAN LTU EQU LEU GTU NEU GEU T`), `BOP` is `bop` [75:74] =
AND/OR/XOR; sources accept `-`/`||` and `ftz` [80] flushes denormal inputs.

The dumped sm120 form always carries the `.BF` (BFONLY) prefix together with FCMP and Bop —
there is no `.BF`-less spelling.  6 CLASS: `fset__RRR_RRR` 0x20a, `fset__RIR_RIR` 0x80a,
`fset__RUR_RUR` 0x1c0a plus the three `fset_simple_*` alternates over the same opcodes, which
drop the Bop and the `Pp` output.  The sm_90 const-bank classes (`RCR`, `RCxR`) are absent
from the sm_120 dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — output-format correction: FSET writes `0x3f800000` (1.0f)
  for TRUE and 0 for FALSE, not `0x00000000`/`0xFFFFFFFF`; the full form needs the `.BF`
  prefix plus FCMP and Bop, e.g. `FSET.BF.LT.AND R4, R10, R11, PT`
  ([`sm90/instr/fset.md`](../../sm90/instr/fset.md) § Verified (SM120 bit-level verification,
  2026-08)).  `tests/asm_construct/test_fmnmx_fset.py` drives 7 FSET cases including
  `.BF.LT.OR` and `.BF.LT.XOR` with `!PT`.
- **RTX 5090** — FCMP and Bop semantics are the same as FSETP: the six ordered ops are FALSE
  when either operand is NaN, the six `*U` ops are TRUE on NaN, `NUM` = neither NaN,
  `NAN` = either NaN.
- **RTX 5090 (pipe level)** — ALU Lite: the GPR result is ready at gap 2 to ALU Lite, ALU
  Heavy and FMA Lite consumers, gap 1 reading the old destination
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results); FSET is one of the
  five-credit ALU-Lite forms, not the ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — the predicate FSET also writes follows the local predicate boundary: 3 fine
  / 4 safe to a selector or `P2R`, 7 fine / 12 coarse to an instruction guard or CBU branch
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **Not measured**: whether `.FTZ` exists in silicon or is always lowered to FSETP, and the
  `_simple` alternates ([`sm90/instr/fset.md`](../../sm90/instr/fset.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: both `FSET.BF` and bare `FSET` write FP32 `1.0` / `0.0` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a0a`, `0xa0a`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fset.md`](../../sm90/instr/fset.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (cuobjdump, sm_90), § Verified (SM120 bit-level verification, 2026-08) — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`alulite_latency.md`](../alulite_latency.md) | mentions `FSET` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `FSET` 3× |
| architecture note | [`sm100/instr/fset.md`](../../sm100/instr/fset.md) | mentions `FSET` 2× |
| decoder | [`tools/decode_fset.py`](../../../tools/decode_fset.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_fsetp.py`](../../../tools/decode_fsetp.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_fmnmx_fset.py`](../../../tests/asm_construct/test_fmnmx_fset.py) | exercises the instruction (presence only) |
| test / probe | [`tests/fset_test.cu`](../../../tests/fset_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/fsetp_test.cu`](../../../tests/fsetp_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fset__RIR_RIR` | `0x80a` | `[/bf] [/fcomp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra :Sb [!]:Pp` |
| `fset__RRR_RRR` | `0x20a` | `[/bf] [/fcomp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra [-] [||] :Rb [!]:Pp` |
| `fset__RUR_RUR` | `0x1c0a` | `[/bf] [/fcomp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra [-] [||] :URb [!]:Pp` |
| `fset_simple__RIR_RIR` *(ALT)* | `0x80a` | `[/bf] [/fcomp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra :Sb` |
| `fset_simple__RRR_RRR` *(ALT)* | `0x20a` | `[/bf] [/fcomp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra [-] [||] :Rb` |
| `fset_simple__RUR_RUR` *(ALT)* | `0x1c0a` | `[/bf] [/fcomp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra [-] [||] :URb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@FSET_Imm`, ``SIDL_NAMES@FSET_Rb`, ``SIDL_NAMES@FSET_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fset__RIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [79:76] | `cmp` | 4 | `fcomp` |
| [80:80] | `ftz` | 1 | `ftz` |
| [75:74] | `iswzA` | 2 | `bop` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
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
| `fset__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `fset__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fset__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fset__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fset__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fset__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `fset__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fset__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fset__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fset__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fset__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fset__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `fset__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fset__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fset__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fset__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fset__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fset_simple__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fset_simple__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fset_simple__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fset_simple__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fset_simple__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fset_simple__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fset_simple__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fset_simple__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fset_simple__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fset_simple__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fset_simple__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fset_simple__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fset_simple__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fset_simple__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
