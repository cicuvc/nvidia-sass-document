# VIMNMX — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`VIMNMX` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x248`, `0x848`, `0x1c48`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Vector integer min/max:** `Rd = min(Ra, Rb)` or `max(Ra, Rb)`, the direction taken from
the `Pp` operand — `PT` selects min, `!PT` selects max — while `fmt` only selects the
domain and width (`U32`, `S32`, `U16x2`, `S16x2`, `U8x4`, `S8x4`).  `.RELU` clamps the
result to ≥ 0 and is legal only for a signed `fmt`.  Fields on sm_120: `fmt` [74:72],
`relu` [76], `Pp` [89:87] with `Pp@not` [90].

The sm_120 dump has exactly the 4-operand shape, 3 CLASS: `RRR` `0x248`, `RIR` `0x848`,
`RUR` `0x1c48` (no const-bank `RCR`/`RCxR`, no `vimnmx_pred_*`), and it pins the predicate
*output* fields `Pu` [83:81] and `cop` [86:84] to 7 — the `Pp` slot is direction-only and
does **not** write a predicate.  With a real destination predicate in that slot the sense
flips: `P0`..`P6` compute **max**, `!P0`..`!P6` compute **min**, and the predicate is left
unchanged ([`sm90/instr/vimnmx.md`](../../sm90/instr/vimnmx.md) § Semantics, § SM120
verification).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — a 15-case battery passes: `U32`/`S32` min-max including
  negatives, `.RELU` clamp-to-0, the `RIR` immediate, the `RUR` uniform register, `U16x2`
  packed min/max, the real-predicate direction flip, and `Pp` not being written by the
  4-operand form — a pre-set `P0=1` survives the instruction
  ([`sm90/instr/vimnmx.md`](../../sm90/instr/vimnmx.md) § SM120 verification
  (`tests/asm_construct/test_vimnmx.py`, RTX 5090),
  [`../../../tests/asm_construct/test_vimnmx.py`](../../../tests/asm_construct/test_vimnmx.py)).
- **RTX 5090** — the assembler reproduces the ptxas encodings bit-for-bit, including the
  direction bit: `VIMNMX.S32 R9, R2, R5, PT` / `!PT` scheduled as `[7:7:{2}:5:1]` (same
  section).
- **RTX 5090** — dynamic leaf is **ALU Lite**, like `IMNMX`: it appears in the measured
  ALU-Lite `int_pipe` group of the scalar-math catalog
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — admission: `VIMNMX` is in the **5**-credit class with `IADD32I`, `ISETP`,
  `IMNMX` (shallow curve `47,48,49,50,51,52,54,56,…`, transition after N=5), not the
  ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: no bypass/forwarding row and no sustained
  issue-to-use stream of its own; nothing exercises the `Pu`/`cop` fields either, since the
  sm_120 encoding pins them to 7.

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a48`, `0xa48`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/vimnmx.md`](../../sm90/instr/vimnmx.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `VIMNMX` 2× |
| architecture note | [`sm100/instr/vimnmx.md`](../../sm100/instr/vimnmx.md) | mentions `VIMNMX` 2× |
| architecture note | [`sm103/instr/vimnmx.md`](../../sm103/instr/vimnmx.md) | mentions `VIMNMX` 2× |
| test / probe | [`tests/asm_construct/test_vimnmx.py`](../../../tests/asm_construct/test_vimnmx.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `vimnmx__RIR_RsIR` | `0x848` | `[/fmt] /RELU("norelu"):relu :Rd :Ra *:Sb [!]:Pp` |
| `vimnmx__RRR_RRR` | `0x248` | `[/fmt] /RELU("norelu"):relu :Rd :Ra :Rb [!]:Pp` |
| `vimnmx__RUR_RUR` | `0x1c48` | `[/fmt] /RELU("norelu"):relu :Rd :Ra :URb [!]:Pp` |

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
| `SIDL_NAME` | ``SIDL_NAMES@VIMNMX_Ib`, ``SIDL_NAMES@VIMNMX_Rb`, ``SIDL_NAMES@VIMNMX_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`vimnmx__RIR_RsIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [74:72] | `pmode` | 3 | `fmt` |
| [76:76] | `memdesc` | 1 | `relu` |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | *7 |
| [86:84] | `cop` | 3 | *7 |
| [31:24] | `Ra` | 8 | `Ra` |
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
| `vimnmx__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `vimnmx__RIR_RsIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `vimnmx__RIR_RsIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `vimnmx__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `vimnmx__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `vimnmx__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU may only be specified if .fmt is a signed data type) |
| `vimnmx__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `vimnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `vimnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `vimnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `vimnmx__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `vimnmx__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `vimnmx__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU may only be specified if .fmt is a signed data type) |
| `vimnmx__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `vimnmx__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `vimnmx__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `vimnmx__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `vimnmx__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `vimnmx__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `vimnmx__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU may only be specified if .fmt is a signed data type) |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
