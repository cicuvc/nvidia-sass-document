# FMNMX — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FMNMX` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x209`, `0x809`, `0x1c09`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 min/max with a comparison predicate output:** `Rd = MIN(Ra, Rb)` or `MAX(Ra, Rb)`.  The
sense is carried by the *predicate write* polarity — `PT` selects MIN, `!PT` selects MAX — and
`Pp` records which operand was selected (`Pp=PT` discards it).  Both sources accept `-`/`||`.
Modifiers: `ftz` [80]; `nan` [81], where the default is IEEE-754-2008 `minNum`/`maxNum` and
`.NAN` switches to IEEE-754-2019 minimum/maximum; and `xorsign` [82], which keeps the min/max
magnitude but forces `sign(Ra) XOR sign(Rb)`.

The `isA` bit [65] plus an input predicate `Pu` [68:66] selects the `_pred` form
(`FMNMX Rd, Pu, Ra, Rb, Pp`).  The sm120 dump has 6 CLASS — `RRR` 0x209, `RIR` 0x809 and `RUR`
0x1c09, each with a base and a `_pred` class; the sm_90 const-bank classes (`RCR`, `RCxR`) are
absent (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the bit-level run reports the sense rule (`PT` = MIN,
  `!PT` = MAX), the NaN split and `.XORSIGN` explicitly: `min(NaN,1) = 1` and
  `min(NaN,NaN) = NaN` for the default (minNum) mode, canonical `0x7fffffff` when either
  operand is NaN under `.NAN`, `min(+0,-0) = -0`, `max(+0,-0) = +0`,
  `min(-1,-2).XORSIGN = +2`, `max(1,-2).XORSIGN = -1`
  ([`sm90/instr/fmnmx.md`](../../sm90/instr/fmnmx.md) § Verified (SM120 bit-level
  verification, 2026-08)).
- **RTX 5090** — `.FTZ` flushes denormal inputs and a denormal result; ptxas emits
  `FMNMX Rd, |Rb|, !PT` for abs-max, and the cublas clamp idiom is the pair
  `FMNMX R0, R0, 255, PT` followed by `FMNMX R0, RZ, R0, !PT`.
- **RTX 5090 (pipe level)** — ALU Lite: the GPR result is ready at gap 2 to ALU Lite, ALU
  Heavy and FMA Lite consumers, and gap 1 reads the old destination
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — FMNMX belongs to the five-credit ALU-Lite class (with `FSEL`, `FSET`,
  `FSETP`, `IMNMX`, `ISETP`, `IADD32I`, `MOV32I` …), not the ~3-credit register
  `IADD`/`MOV`/`SEL` class ([`fixed_admission_depth.md`](../fixed_admission_depth.md)
  § Homogeneous depths).
- **Not measured**: the `_pred` (`isA=1`) forms and the const-bank forms have no silicon
  vector, and whether a 3-input `max.f32 d, a, b, c` maps onto `_pred` is unresolved
  ([`sm90/instr/fmnmx.md`](../../sm90/instr/fmnmx.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — `.IS_A` predicate output (`FMNMX.IS_A R11, P1, R8, R9, PT`) verified on ordered and NaN inputs ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a09`, `0xa09`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fmnmx.md`](../../sm90/instr/fmnmx.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (cuobjdump, sm_90), § Verified (SM120 bit-level verification, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`alulite_latency.md`](../alulite_latency.md) | mentions `FMNMX` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `FMNMX` 3× |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `FMNMX` 3× |
| decoder | [`tools/decode_fmnmx.py`](../../../tools/decode_fmnmx.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_fmnmx_fset.py`](../../../tests/asm_construct/test_fmnmx_fset.py) | exercises the instruction (presence only) |
| test / probe | [`tests/fmnmx_test.cu`](../../../tests/fmnmx_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fmnmx__RIR_RIR` | `0x809` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra :Sb [!]:Pp` |
| `fmnmx__RRR_RRR` | `0x209` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra [-] [||] :Rb [!]:Pp` |
| `fmnmx__RUR_RUR` | `0x1c09` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra [-] [||] :URb [!]:Pp` |
| `fmnmx_pred__RIR_RIR` | `0x809` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/is_A] :Rd :Pu [-] [||] :Ra :Sb [!]:Pp` |
| `fmnmx_pred__RRR_RRR` | `0x209` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/is_A] :Rd :Pu [-] [||] :Ra [-] [||] :Rb [!]:Pp` |
| `fmnmx_pred__RUR_RUR` | `0x1c09` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/is_A] :Rd :Pu [-] [||] :Ra [-] [||] :URb [!]:Pp` |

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
| `SIDL_NAME` | ``SIDL_NAMES@FMNMX_Imm`, ``SIDL_NAMES@FMNMX_Rb`, ``SIDL_NAMES@FMNMX_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fmnmx__RIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [81:81] | `input_reg_sz_32_dist` | 1 | `nan` |
| [82:82] | `memdesc` | 1 | `xorsign` |
| [65:65] | `isA` | 1 | 0 |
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
| `fmnmx__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmnmx__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmnmx__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fmnmx__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fmnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fmnmx__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fmnmx__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fmnmx__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmnmx__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmnmx__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fmnmx__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fmnmx__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fmnmx_pred__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmnmx_pred__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmnmx_pred__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fmnmx_pred__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fmnmx_pred__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmnmx_pred__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmnmx_pred__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fmnmx_pred__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fmnmx_pred__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fmnmx_pred__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmnmx_pred__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmnmx_pred__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fmnmx_pred__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fmnmx_pred__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
