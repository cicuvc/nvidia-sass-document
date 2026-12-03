# I2F — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`I2F` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x306`, `0x312`, `0x906`, `0x912`, `0x1d06`, `0x1d12`, **24 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Legacy scalar integer-to-float conversion on `mio_pipe` (`VIRTUAL_QUEUE=$VQ_MUFU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`): converts signed or unsigned 8/16/32/64-bit integer `Rb` to `F32`, `F16`, `BF16`, or `F64` (`{Rd, Rd+1}` even pair for `F64`), with `Round1` rounding (`RN` default, `.RZ` = 3).  Modern `ptxas` prefers `I2FP` on `int_pipe` for 32-bit→F32 conversions; `I2F` remains the MUFU-dispatched form (and handles `F64` destinations).  On `sm_120`, constant-bank forms are removed relative to `sm_90`.

## Measured behaviour

- **Integer-to-float conversions (GB202, sm_120):** verified `I2F.F32.{S32,U32,S16,U16}` and `I2F.F64.{S32,U32,S64}` bit-exact against Python references, including `Round1` (`RN` / `.RZ`) rounding and 64-bit destination register pairs `{Rd, Rd+1}`.  ([`sm90/instr/i2f.md`](../../sm90/instr/i2f.md), [`tests/asm_construct/test_conversions.py`](../../../tests/asm_construct/test_conversions.py).)
- **MIO/XU queue & scoreboard (GB202, sm_120):** executes on `mio_pipe` (`VQ_MUFU`, decoupled RD/WR scoreboards); consumers wait on `dst_wr_sb` via `req_bit_set`.  ([`sm90/instr/i2f.md`](../../sm90/instr/i2f.md), [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md).)

## sm_90 ↔ sm_120

Present in both dumps: **40** sm_90 CLASS variant(s) vs **24** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `CX_16b`, `CX_32b`, `CX_64b`, `CX_8b`, `Cb_16b`, `Cb_32b`, `Cb_64b`, `Cb_8b`.

sm_90-only encodings: `0x1b06`, `0x1b12`, `0xb06`, `0xb12`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/i2f.md`](../../sm90/instr/i2f.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Empirical status, § Verified: silicon-verified semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| architecture note | [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md) | mentions `I2F` 5× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `I2F` 2× |
| architecture note | [`sm89/scalar_math_pipelines.md`](../../sm89/scalar_math_pipelines.md) | mentions `I2F` 2× |
| test / probe | [`tests/asm_construct/probe_mio_queue_depth.py`](../../../tests/asm_construct/probe_mio_queue_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mio_topology.py`](../../../tests/asm_construct/probe_mio_topology.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_urf_cross_pipe.py`](../../../tests/asm_construct/probe_urf_cross_pipe.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_conversions.py`](../../../tests/asm_construct/test_conversions.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `i2f_Rd64__IS_32b` | `0x912` | `[/dstfmt] /S32ONLY("S32"):srcfmt /Round1("RN"):rnd :Rd *:Sb` |
| `i2f_Rd64__IS_64b` | `0x912` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd *:Sb` |
| `i2f_Rd64__IU_32b` | `0x912` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd *:Sb` |
| `i2f_Rd64__IU_64b` | `0x912` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd *:Sb` |
| `i2f_Rd64__Rb_16b` | `0x312` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd :Rb /HSEL("H0"):hsel` |
| `i2f_Rd64__Rb_32b` | `0x312` | `[/dstfmt] /SRCFMT_U32_S32("S32"):srcfmt /Round1("RN"):rnd :Rd :Rb` |
| `i2f_Rd64__Rb_64b` | `0x312` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd :Rb` |
| `i2f_Rd64__Rb_8b` | `0x312` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd :Rb /B3B0("B0"):bsel` |
| `i2f_Rd64__UR_16b` | `0x1d12` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd :URb /HSEL("H0"):hsel` |
| `i2f_Rd64__UR_32b` | `0x1d12` | `[/dstfmt] /SRCFMT_U32_S32("S32"):srcfmt /Round1("RN"):rnd :Rd :URb` |
| `i2f_Rd64__UR_64b` | `0x1d12` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd :URb` |
| `i2f_Rd64__UR_8b` | `0x1d12` | `[/dstfmt] [/srcfmt] /Round1("RN"):rnd :Rd :URb /B3B0("B0"):bsel` |
| `i2f__IS_32b` | `0x906` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt /S32ONLY("S32"):srcfmt /Round1("RN"):rnd :Rd *:Sb` |
| `i2f__IS_64b` | `0x912` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd *:Sb` |
| `i2f__IU_32b` | `0x906` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd *:Sb` |
| `i2f__IU_64b` | `0x912` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd *:Sb` |
| `i2f__Rb_16b` | `0x306` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd :Rb /HSEL("H0"):hsel` |
| `i2f__Rb_32b` | `0x306` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt /SRCFMT_U32_S32("S32"):srcfmt /Round1("RN"):rnd :Rd :Rb` |
| `i2f__Rb_64b` | `0x312` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd :Rb` |
| `i2f__Rb_8b` | `0x306` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd :Rb /B3B0("B0"):bsel` |
| `i2f__UR_16b` | `0x1d06` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd :URb /HSEL("H0"):hsel` |
| `i2f__UR_32b` | `0x1d06` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt /SRCFMT_U32_S32("S32"):srcfmt /Round1("RN"):rnd :Rd :URb` |
| `i2f__UR_64b` | `0x1d12` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd :URb` |
| `i2f__UR_8b` | `0x1d06` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :Rd :URb /B3B0("B0"):bsel` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Rb_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@I2F64_I`, ``SIDL_NAMES@I2F64_R`, ``SIDL_NAMES@I2F64_URb`, ``SIDL_NAMES@I2F_I`, ``SIDL_NAMES@I2F_R`, … (+1) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FMA64`, `$VQ_MUFU` |

## Encoding

Bit map of the first layout (`i2f_Rd64__IS_32b`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:75] | `sz` | 3 | *dstfmt |
| [85:84]+[74:74] | `srcfmt` | 3 | *srcfmt |
| [79:78] | `stride` | 2 | `rnd` |
| [23:16] | `Rd` | 8 | `Rd` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `i2f_Rd64__IS_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__IS_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__IS_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__IS_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__IS_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__IS_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__IU_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__IU_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__IU_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__IU_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__IU_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__Rb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__Rb_16b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__Rb_16b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2f_Rd64__Rb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `i2f_Rd64__Rb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__Rb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__Rb_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__Rb_32b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2f_Rd64__Rb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__Rb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__Rb_64b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2f_Rd64__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `i2f_Rd64__Rb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__Rb_8b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__Rb_8b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__Rb_8b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2f_Rd64__Rb_8b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__UR_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__UR_16b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__UR_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2f_Rd64__UR_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `i2f_Rd64__UR_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__UR_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__UR_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__UR_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2f_Rd64__UR_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__UR_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__UR_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__UR_64b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2f_Rd64__UR_64b` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `i2f_Rd64__UR_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f_Rd64__UR_8b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f_Rd64__UR_8b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `i2f_Rd64__UR_8b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2f_Rd64__UR_8b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__IS_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__IS_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__IS_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__IS_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__IU_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__IU_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__IU_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__Rb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__Rb_16b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2f__Rb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `i2f__Rb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__Rb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__Rb_32b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2f__Rb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__Rb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__Rb_64b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2f__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `i2f__Rb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__Rb_8b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__Rb_8b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2f__Rb_8b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__UR_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__UR_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2f__UR_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `i2f__UR_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__UR_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__UR_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2f__UR_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__UR_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__UR_64b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2f__UR_64b` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `i2f__UR_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2f__UR_8b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2f__UR_8b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2f__UR_8b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `mio_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
