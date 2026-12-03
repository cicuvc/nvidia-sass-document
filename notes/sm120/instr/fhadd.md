# FHADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FHADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x221`, `0x1e21`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Scalar half-format add:** one 16-bit element from `Ra` plus `Rc`, with a single 32-bit
destination.  The dump names the format selector `mode16` [82] (`DSTFMT_F16_BF16`, `.F16`
default, `.BF16` alternative) and puts an `EXTRACT` token on `Ra` ([83], `H0` default) that
selects which halfword of that source feeds the operation; `Rc` has no extract field and is a
plain 32-bit source label.  Both sources take negate `-` and absolute `||`.  This is not the
packed-two-lane `HADD2` shape: there is no `iswzA`/`iswzB` output-lane swizzle and
`IDEST_SIZE` is 32, i.e. one scalar write.

Arithmetic modifiers are `rnd` [79:78] (`Round1`, RN default) and `sat` [77] (`SAT`).  The
`ftz` bit [80] is fixed to 0 for both dumped CLASSes, so the sm_120 form has no `.FTZ`
spelling.  The dumped encoding has a register (`Rc`) and a uniform-source (`URc`) CLASS; no
const-bank or immediate form exists, and `sm_90` has no `FHADD` at all (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `FHADD` is one of the dynamically measured FMA-Lite
  producers, exercised in both `.F16` and `.BF16` modes; the probe writes
  `FHADD.F16 R40, R24, R27` and `FHADD.BF16 R40, R24, R27`
  ([`fmalite_latency.md`](../fmalite_latency.md) § Scope).
- **RTX 5090** — the architectural result is the formatted FP32 value (`0x3f800000` for half
  1.0 added to 0) and reaches ALU Lite, FMA Lite and FMA Heavy at gap 2.  The ALU-Heavy
  consumer is different: at gap 2 it reads the raw 16-bit payload (`0x00003c00` `.F16`,
  `0x00003f80` `.BF16`) and only becomes final at gap 3 with fine fillers / gap 4 with one
  coarse filler ([`fmalite_latency.md`](../fmalite_latency.md) § Scalar FP16/BF16 result has
  two observable representations).
- **RTX 5090** — the leaf counter places `FHADD` on FMA Lite (+128 per 128-instruction
  stream), explicitly not on the packed-two-lane FP16 pipe
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Lite).
- **Not measured**: `.SAT`, the `H1` extract selection and the uniform-source CLASS have no
  probe, and only the default RN form appears in the measured set.  The gap-2 ALU-Heavy value
  is read as the raw 16-bit payload here and as `Ra` on the B200 part
  ([`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) § FMA
  Heavy and Lite); the probe's inputs, where the half input equals the half result, do not
  separate the two readings.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: mixed-precision `F16`/`BF16` (`H0`/`H1` extract of `Ra`) + `F32` `Rc` → `F32` `Rd`, plus `.SAT` `[0.0, 1.0]` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`FHADD` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`fmalite_latency.md`](../fmalite_latency.md) | mentions `FHADD` 4× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `FHADD` 3× |
| architecture note | [`sm100/OVERVIEW.md`](../../sm100/OVERVIEW.md) | mentions `FHADD` 2× |
| test / probe | [`tests/asm_construct/probe_fmalite_latency.py`](../../../tests/asm_construct/probe_fmalite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_raw_vector_recheck.py`](../../../tests/asm_construct/probe_scalar_raw_vector_recheck.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fhadd__RR` | `0x221` | `/DSTFMT_F16_BF16("F16"):mode16 /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra /EXTRACT("H0"):extract_a [-] [||] :Rc` |
| `fhadd__RU` | `0x1e21` | `/DSTFMT_F16_BF16("F16"):mode16 /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra /EXTRACT("H0"):extract_a [-] [||] :URc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@FADD_Rb`, ``SIDL_NAMES@FADD_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fhadd__RR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | 1 |
| [82:82] | `memdesc` | 1 | `mode16` |
| [80:80] | `ftz` | 1 | *0 |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [83:83] | `nottid0` | 1 | `extract_a` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [39:32] | `Rb` | 8 | `Rc` |
| [62:62] | `Sb_absolute` | 1 | Rc@absolute |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rc@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `fhadd__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fhadd__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fhadd__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `fhadd__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `fhadd__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fhadd__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fhadd__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fhadd__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `fhadd__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fhadd__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `FHADD`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
