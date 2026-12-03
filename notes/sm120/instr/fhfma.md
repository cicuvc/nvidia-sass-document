# FHFMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FHFMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x223`, `0x1c23`, `0x1e23`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Scalar half-format fused multiply-add:** `Rd = Ra * Rb + Rc` with one rounding, where the
two multiplicands are single 16-bit elements and the destination is one 32-bit register.
`mode16` [82] (`DSTFMT_F16_BF16`, `.F16` default, `.BF16` alternative) selects the format,
and an `EXTRACT` token picks the source halfword on each multiplicand — [83] for `Ra` and
[84] for `Rb`, both defaulting to `H0`.  The addend `Rc` has no extract field and is a plain
32-bit source label, and there is no `iswzA`/`iswzB` output-lane swizzle, so this is a scalar
half-input operation and not the packed-two-lane `HFMA2`.

All three sources take negate `-` and absolute `||`.  Arithmetic modifiers are `rnd` [79:78]
(`Round1`, RN default), `sat` [77] (`SAT`) and the two-bit `fmz` field [80],[76], which all
three dumped CLASSes fix to 0 — no `.FMZ`/`.FTZ` suffix is spellable on sm_120.  The dumped
encoding has three CLASSes: register `Rc`, uniform `URc` and uniform `URb`; const-bank and
immediate forms are absent, and `sm_90` has no `FHFMA` at all (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — measured FMA-Lite producer in both `.F16` and `.BF16`
  modes; the probe writes `FHFMA.F16 R40, R24, R27, R28`
  ([`fmalite_latency.md`](../fmalite_latency.md) § Scope).
- **RTX 5090** — a format conversion sits between the arithmetic result and the register
  write: the formatted FP32 result (`0x3f800000` for the probe's half 1.0) reaches ALU Lite,
  FMA Lite and FMA Heavy at gap 2, while the ALU-Heavy consumer reads the raw 16-bit payload
  (`0x00003c00` `.F16`, `0x00003f80` `.BF16`) at gap 2 and is final at gap 3 fine / gap 4
  coarse ([`fmalite_latency.md`](../fmalite_latency.md) § Scalar FP16/BF16 result has two
  observable representations).
- **RTX 5090** — leaf counter: FMA Lite, +128 per 128-instruction stream
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Lite), i.e. the
  same leaf as the register `FFMA`, not the packed FP16 pipe.
- **Not measured**: `.SAT`, the `H1` extract selection, the two uniform-source CLASSes and
  any throughput curve of its own.  The gap-2 ALU-Heavy value is read as the raw 16-bit
  payload on GB202 and as `Ra` on the B200 part
  ([`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) § FMA
  Heavy and Lite); the probe's inputs do not separate the two readings.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: mixed-precision `F16`/`BF16` `Ra * Rb + F32 Rc → F32 Rd` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`FHFMA` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`fmalite_latency.md`](../fmalite_latency.md) | mentions `FHFMA` 4× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `FHFMA` 3× |
| architecture note | [`sm100/OVERVIEW.md`](../../sm100/OVERVIEW.md) | mentions `FHFMA` 2× |
| test / probe | [`tests/asm_construct/probe_fmalite_latency.py`](../../../tests/asm_construct/probe_fmalite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_raw_vector_recheck.py`](../../../tests/asm_construct/probe_scalar_raw_vector_recheck.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fhfma__RRR` | `0x223` | `/DSTFMT_F16_BF16("F16"):mode16 /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra /EXTRACT("H0"):extract_a [-] [||] :Rb /EXTRACT("H0"):extract_b [-] [||] :Rc` |
| `fhfma__RRU` | `0x1e23` | `/DSTFMT_F16_BF16("F16"):mode16 /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra /EXTRACT("H0"):extract_a [-] [||] :Rb /EXTRACT("H0"):extract_b [-] [||] :URc` |
| `fhfma__RUR` | `0x1c23` | `/DSTFMT_F16_BF16("F16"):mode16 /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra /EXTRACT("H0"):extract_a [-] [||] :URb /EXTRACT("H0"):extract_b [-] [||] :Rc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@FFMA_Rb_Rc`, ``SIDL_NAMES@FFMA_Rb_URc`, ``SIDL_NAMES@FFMA_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fhfma__RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | 1 |
| [82:82] | `memdesc` | 1 | `mode16` |
| [80:80]+[76:76] | `fmz` | 2 | *0 |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [83:83] | `nottid0` | 1 | `extract_a` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [39:32] | `Rb` | 8 | `Rb` |
| [84:84] | `clear` | 1 | `extract_b` |
| [62:62] | `Sb_absolute` | 1 | Rb@absolute |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rb@negate |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [74:74] | `watch` | 1 | Rc@absolute |
| [75:75] | `sz` | 1 | Rc@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_7(batch_t,usched_info,reuse_src_a,reuse_src_b,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `fhfma__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fhfma__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fhfma__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fhfma__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `fhfma__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `fhfma__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fhfma__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fhfma__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fhfma__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fhfma__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `fhfma__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fhfma__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fhfma__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fhfma__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fhfma__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fhfma__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `fhfma__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `fhfma__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `FHFMA`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
