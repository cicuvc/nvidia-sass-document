# MXQMMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`MXQMMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x47e`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Block-scaled tensor-core MMA with the smaller (S2_6) element format.**  The sm_120 dump
gives `MXQMMA` one CLASS, `mxqmma_scale_`, on opcode `0x47e`, with the operand shape
`Rd, Ra, Rb, Rc, Re, Rh, URi` plus the `!UPp` uniform predicate: `Re` is the scale-A data,
`Rh` the scale-B data and `URi` the uniform selector, exactly the roles measured for
`QMMA.SF` ([`sm90/arch/hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § QMMA.SF —
block scaling).  Unlike `OMMA`, neither source takes a negate modifier, and there are no
row/col or 2:4-sparse CLASSes.  Sizes are fixed by the CLASS rather than by an operand
enum: `IDEST`/`ISRC_A`/`ISRC_C` = 128, `ISRC_B` = 64, `ISRC_E`/`ISRC_H`/`ISRC_I` = 32
([`../instr/mxqmma.md`](../instr/mxqmma.md)).

The `FORMAT` also lists `size`, `dstfmt`, `srcFmtA`, `srcFmtB` and `scalefmt` as optional
modifiers and pins `scaleVectorSz` to `1X`; the dump's legal-encoding table for this CLASS
declares only register range/alignment errors and the `batch_t`/`usched_info`/`reuse`
combination error — no srcFmt or size combination is rejected.  `URi` is the 8-bit field
[77:73]+[62:60] and `Rh` [59:52] carries its own reuse bit [51]
([`../instr/mxqmma.md`](../instr/mxqmma.md)).

Its role is fixed by the fp8/4-bit family: the note calls `MXQMMA.SF` (`0x47e`) the
smaller-format (**S2_6**) sibling of `QMMA.SF` (`0x47a`), and the decoder treats it as the
`QMMA.SF` shape at size `16832` with the `E4M3…E2M1` format enum and the `.E8` scale
format ([`decode_qmma.py`](../../../tools/decode_qmma.py)).

## Measured behaviour

- **No measurement of `MXQMMA` exists in the repo** — it appears only as a decoder target
  and as an exclusion entry in the scalar-pipe coverage gate
  ([`probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py)),
  so nothing below is a fact about this specific opcode.
- **RTX 5090** — the closest measured fact is the block-scaling behaviour of the
  `QMMA.SF` sibling on the same `.E8` scale operands: E8M0 `0x7F`/`0x80`/`0x7E` give
  1×/2×/0.5×, `Re`×`Rh` composes, and `URi`'s low 2 bits pick the `Re` byte (only `sel=0`
  was legal for `OMMA`, while `QMMA.SF` accepted `sel=0..3`)
  ([`test_qmma_sf.py`](../../../tests/asm_construct/test_qmma_sf.py),
  [`hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § OMMA.SF).
- **RTX 5090** — pipe occupancy is likewise unmeasured for `MXQMMA`; the only tensor
  admission numbers on GB202 belong to the tested forms `HMMA.16816.F32.BF16` and
  `QMMA.16832.F32.E4M3.E4M3` (32 clocks/instruction) and `IMMA.16816.U8.U8`
  (16 clocks/instruction)
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission and
  subpipes).
- **RTX 5090 (GB202, sm_120)** — `MXQMMA.SF.16832.F32.S2_6.S2_6.E8.1X` executes on GB202 silicon (`S2_6` `1.0`, `E8` scale `1.0`, `K=32` → exact `32.0`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`MXQMMA` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `MXQMMA` 1× |
| architecture note | [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) | mentions `MXQMMA` 1× |
| decoder | [`tools/decode_qmma.py`](../../../tools/decode_qmma.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `mxqmma_scale_` | `0x47e` | `[/sf] [/size] [/dstfmt] [/srcFmtA] [/srcFmtB] [/scalefmt] /ONLY1X("1X"):scaleVectorSz :Rd :Ra :Rb :Rc [!]:UPp :Re :Rh :URi` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `128` |
| `ILABEL_Ra_SIZE` | `128` |
| `ILABEL_Rb_SIZE` | `64` |
| `ILABEL_Rc_SIZE` | `128` |
| `ILABEL_Re_SIZE` | `32` |
| `ILABEL_Rh_SIZE` | `32` |
| `ILABEL_URi_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `128` |
| `ISRC_B_SIZE` | `64` |
| `ISRC_C_SIZE` | `128` |
| `ISRC_E_SIZE` | `32` |
| `ISRC_H_SIZE` | `32` |
| `ISRC_I_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@MXQMMA_Rb_Rc_Scale` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`mxqmma_scale_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [47:40] | `Re` | 8 | `Re` |
| [59:52] | `Rh` | 8 | `Rh` |
| [51:51] | `reuse_src_h` | 1 | `reuse_src_h` |
| [77:73]+[62:60] | `URi` | 8 | `URi` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_3(batch_t,usched_info,reuse_src_b) |
| [90:87] | `op` | 4 | TABLES_Pnz_0(UPp@not,UPp) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `mxqmma_scale_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mxqmma_scale_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `mxqmma_scale_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `mxqmma_scale_` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `mxqmma_scale_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `mxqmma_scale_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `mxqmma_scale_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `mxqmma_scale_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `mxqmma_scale_` | `OOR_REG_ERROR` | Register Re is out of range |
| `mxqmma_scale_` | `OOR_REG_ERROR` | Register Rh is out of range |
| `mxqmma_scale_` | `OOR_REG_ERROR` | Uniform register URi is out of range |
| `mxqmma_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `mxqmma_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `MXQMMA`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
