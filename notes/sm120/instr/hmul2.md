# HMUL2 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`HMUL2` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x232`, `0x832`, `0x1c32`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Packed FP16x2 multiply:** `Rd.h0 = Ra.h0 * Rb.h0` and `Rd.h1 = Ra.h1 * Rb.h1` — two
independent binary16 multiplies.  Unlike `HFMA2`/`HADD2` there is no accumulator
(`ISRC_C_SIZE = 0`): a clean two-source op with negate/absolute on both operands and a 2-bit
`ISWZA` swizzle on each (`H0_H0`/`H1_H1` broadcast the named halfword, `H1_H0` passes the lanes
through).  `ofmt` is `F16_V2`/`BF16_V2`, `fmz` uses the `FMZ_hfma2` enum, `sat` is a single bit
applying standard PTX/IEEE unit-interval clamping `clamp(x, 0.0, 1.0)` per lane (`NaN → +0.0`),
and `BF16_V2` forbids `.FMZ`/`.FTZ`/`.SAT`.  There is no MMA and no RELU variant.

The encoding is a stripped HFMA2: the `Rc` register at [71:64], `iswzC` at [82:81] and the `Rc`
negate/absolute bits [84]/[83] are gaps, and HFMA2's 3-bit `iswzB` collapses to a 2-bit `ISWZA`
at [61:60], so `Ra`/`Rb`/`Rd` sit at exactly the HFMA2 bit positions.  ptxas emits it directly
instead of lowering through an FMA: PTX `mul.f16x2` → `HMUL2 Rd, Ra, Rb`.

The sm_120 dump has `RR` 0x232, `RI` 0x832 and `RU` 0x1c32, each with a `fixed` ALT copy (6
CLASS); the sm_90 const-bank forms `RC` 0xa32 and `RCx` 0x1a32 are missing from it.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the RRR form (opcode 0x232) is functionally verified
  ([`test_hadd2_hmul2.py`](../../../tests/asm_construct/test_hadd2_hmul2.py)): per-lane
  multiply `(2,5)*(3,7) = (6,35)`, negate/absolute on `Rb` giving `(-6,-35)`, and the swizzles
  `Ra.H1_H1 → (15,35)`, `Rb.H0_H0 → (6,15)`
  ([`sm90/instr/hmul2.md`](../../sm90/instr/hmul2.md) § Verified: semantics verified (SM120)).
- **RTX 5090 (GB202, sm_120)** — `nofmz` preserves denormal results (`denorm 0x1 × 2 = 0x2`,
  still denormal) while `.FTZ` flushes to 0; `.SAT` is standard unit-interval clamping
  `clamp(x, 0.0, 1.0)` per lane: `(-0.5, 0.25) → (0.0, 0.25)`, `(0.5, 0.75) → (0.5, 0.75)`,
  `(1.0, 1.5) → (1.0, 1.0)`, `(NaN, -inf) → (0.0, 0.0)`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — the family counts once on `fmalite` **and** once on `fmaheavy` per instruction,
  about `0.5` inst/clock, and predicated-off forms still hold substantial math throttle
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Nsight Compute cross-check).
- **RTX 5090** — the packed result is broadcast to ALU Lite, ALU Heavy, FMA Lite and FMA Heavy
  all at t+2; gap 1 reads the settled old destination
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **Compiler behaviour (ptxas on the sm_90 dump)** — `mul.f16x2` and `__half2 a * b` stay
  `HMUL2 Rd, Ra, Rb`, unlike `add.f16x2` which becomes `HFMA2.MMA`; cublas-disassembled code
  emits the `.H0_H0`/`.H1_H1` swizzle suffixes directly.

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RC`, `RCx`.

sm_90-only encodings: `0x1a32`, `0xa32`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hmul2.md`](../../sm90/instr/hmul2.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Compiler behavior (ptxas, sm_90, CUDA 13.1), § Verified encodings (cuobjdump, sm_90), § Verified: semantics verified (SM120, clean hand-built ELF, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `HMUL2` 4× |
| architecture note | [`sm80/scalar_math_pipelines.md`](../../sm80/scalar_math_pipelines.md) | mentions `HMUL2` 3× |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `HMUL2` 3× |
| decoder | [`tools/decode_hmul2.py`](../../../tools/decode_hmul2.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_hadd2_hmul2.py`](../../../tests/asm_construct/test_hadd2_hmul2.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fp16_latency.py`](../../../tests/asm_construct/probe_fp16_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hmul2__RI` | `0x832` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1` |
| `hmul2__RR` | `0x232` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZA("H1_H0"):iswzB` |
| `hmul2__RU` | `0x1c32` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZA("H1_H0"):iswzB` |
| `hmul2_fixed__RI` *(ALT)* | `0x832` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1` |
| `hmul2_fixed__RR` *(ALT)* | `0x232` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZA("H1_H0"):iswzB` |
| `hmul2_fixed__RU` *(ALT)* | `0x1c32` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZA("H1_H0"):iswzB` |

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
| `SIDL_NAME` | ``SIDL_NAMES@HMUL2_Imm`, ``SIDL_NAMES@HMUL2_Rb`, ``SIDL_NAMES@HMUL2_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hmul2__RI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [85:85]+[78:78] | `ofmt` | 2 | `ofmt` |
| [80:80]+[76:76] | `fmz` | 2 | `fmz` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [75:74] | `iswzA` | 2 | `iswzA` |
| [63:48] | `Sc` | 16 | Sb convertFloatType(ofmt == `OFMT_F16_V2_BF16_V2@BF16_V2, E8M7Imm, F16Imm) |
| [47:32] | `Sb` | 16 | Sb1 convertFloatType(ofmt == `OFMT_F16_V2_BF16_V2@BF16_V2, E8M7Imm, F16Imm) |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `hmul2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmul2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hmul2__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmul2__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmul2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmul2__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmul2__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmul2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ not .FTZ may be specified) |
| `hmul2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hmul2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmul2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hmul2__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmul2__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmul2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmul2__RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmul2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmul2__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hmul2__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmul2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ not .FTZ may be specified) |
| `hmul2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hmul2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmul2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hmul2__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmul2__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmul2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmul2__RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hmul2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmul2__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmul2__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmul2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ not .FTZ may be specified) |
| `hmul2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hmul2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmul2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hmul2_fixed__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmul2_fixed__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmul2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmul2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmul2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmul2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ not .FTZ may be specified) |
| `hmul2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hmul2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmul2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hmul2_fixed__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmul2_fixed__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmul2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmul2_fixed__RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmul2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmul2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hmul2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmul2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ not .FTZ may be specified) |
| `hmul2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hmul2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmul2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hmul2_fixed__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmul2_fixed__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmul2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmul2_fixed__RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hmul2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmul2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmul2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmul2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ not .FTZ may be specified) |
| `hmul2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
