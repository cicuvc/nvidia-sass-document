# FSEL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FSEL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x208`, `0x808`, `0x1c08`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 conditional select:** `Rd = Pp ? Ra : Rb` — a per-lane mux whose sources carry the
float modifiers `-` (negate) and `||` (absolute), plus `.FTZ` [80] for denormal-input
flushing.  It is the float twin of `SEL` (opcode 0x207): same shape, same pipe, extra float
modifiers, base opcode 0x208.  The select predicate is written `[!]Pp` (`Pp` [89:87] with
`Pp@not` [90]); unlike FSETP no predicate is *produced*, so the only outputs are `Rd` and the
write/anti-dependency effects.

The dumped sm120 encoding has the register (`fsel__RRR_RRR`, 0x208), Sb-immediate
(`fsel__RIR_RIR`, 0x808) and uniform-register (`fsel__RUR_RUR`, 0x1c08) forms — 3 CLASS.  The
sm_90 dump's const-bank classes (`RCR`, `RCxR`) are absent from the sm_120 dump (see *sm_90 ↔
sm_120*); `INSTRUCTION_TYPE` is still `INST_TYPE_COUPLED_MATH`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — no FSEL-specific arithmetic or bit-level verification exists:
  the sm_90 note carries only the encoding and a "1 cycle output typical" remark that is not a
  silicon result ([`sm90/instr/fsel.md`](../../sm90/instr/fsel.md) § Latency), so only the
  pipe-level measurements below apply.
- **RTX 5090 (pipe level, applies here)** — as a measured ALU-Lite producer, FSEL's GPR
  result is ready at gap 2 to ALU Lite, ALU Heavy and FMA Lite consumers, with gap 1 reading
  the old destination ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — FSEL is one of the five-credit ALU-Lite forms (`FSEL`, `FSET`, `FSETP`,
  `FMNMX`, `IMNMX`, `ISETP`, `IADD32I`, `MOV32I` …), distinct from the ~3-credit register
  `IADD`/`MOV`/`SEL` class ([`fixed_admission_depth.md`](../fixed_admission_depth.md)
  § Homogeneous depths), and NCU puts it on ALU Lite
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Official Heavy/Lite
  hierarchy).
- **RTX 5090** — the predicate *input* has no FSEL-specific vector; the nearest measured edge
  is the ALU-Lite selector operand, ready at 3 fine / 4 safe, versus 7 fine / 12 coarse for an
  instruction guard or CBU branch ([`alulite_latency.md`](../alulite_latency.md)
  § Predicate results).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `PT`/`!PT` selection and `.FTZ` subnormal flushing ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a08`, `0xa08`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fsel.md`](../../sm90/instr/fsel.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) | mentions `FSEL` 25× |
| architecture note | [`alulite_latency.md`](../alulite_latency.md) | mentions `FSEL` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `FSEL` 3× |
| test / probe | [`tests/asm_construct/probe_fsel_lop3_background.py`](../../../tests/asm_construct/probe_fsel_lop3_background.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fsel_raw_rate.py`](../../../tests/asm_construct/probe_fsel_raw_rate.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fsel__RIR_RIR` | `0x808` | `/FTZ("noftz"):ftz :Rd [-] [||] :Ra :Sb [!]:Pp` |
| `fsel__RRR_RRR` | `0x208` | `/FTZ("noftz"):ftz :Rd [-] [||] :Ra [-] [||] :Rb [!]:Pp` |
| `fsel__RUR_RUR` | `0x1c08` | `/FTZ("noftz"):ftz :Rd [-] [||] :Ra [-] [||] :URb [!]:Pp` |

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
| `SIDL_NAME` | ``SIDL_NAMES@FSEL_Imm`, ``SIDL_NAMES@FSEL_Rb`, ``SIDL_NAMES@FSEL_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fsel__RIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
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
| `fsel__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fsel__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsel__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fsel__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fsel__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fsel__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsel__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fsel__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fsel__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fsel__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fsel__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsel__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fsel__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fsel__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
