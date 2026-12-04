# VIADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`VIADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x236`, `0x836`, `0x1c36`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Vector integer add.** `Rd = (±Ra) + (±Rb)`, with at most one
negate — negating both operands is an illegal combination (the dump's `nA-Rb` / `Ra-nB`
conditions, rejected by the assembler).  `fmt` selects the arithmetic width and signedness
(`U32`, `U16x2`, `S32`, `S16x2`, `U8x4`, `S8x4`), and `.ISAT` saturates **per lane** instead
of wrapping: `S32` at ±2^31, `U32` at `0xFFFFFFFF`, `S16x2` per half-word.  Fields on
sm_120: `fmt` [75:73], `Ra@negate` [72], `Rb@negate` [63], `isat` [80].

The sm_120 dump carries 3 CLASS — `RRR` `0x236`, `RuIR` `0x836`, `RUR` `0x1c36` — so the
sm_90 const-bank `RCR`/`RCxR` shapes are absent, while the `[-]Ra` negate and `.ISAT` are
new relative to the sm_90 surface ([`sm90/instr/viadd.md`](../../sm90/instr/viadd.md)
§ SM120 verification).  It is a scheduling-balance op: `ptxas` uses `IADD3` for plain
integer adds on this part and emits VIADD only where the mixed integer/float balance pays
(same section).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the whole modifier surface executes as specified: a 14-case
  battery plus byte checks passes, covering `[-]Rb` → `Ra - Rb`, `[-]Ra` → `-Ra + Rb`,
  `.ISAT` per-lane saturation (e.g. `{0x7FFF,0x8000}+{1,1}` → `{0x7FFF,0x8001}`: the high
  lane clamps at +max, the low lane `0x8000+1` is not an overflow), packed wrap without
  `.ISAT`, and the `RIR` immediate and `RUR` uniform-register forms
  ([`sm90/instr/viadd.md`](../../sm90/instr/viadd.md) § SM120 verification
  (`tests/asm_construct/test_viadd.py`, RTX 5090),
  [`../../../tests/asm_construct/test_viadd.py`](../../../tests/asm_construct/test_viadd.py)).
- **RTX 5090** — its *dynamic* leaf is **ALU Lite**, not the static `fmalighter_pipe` family
  the dump assigns it: 128 instances increment
  `smsp__inst_executed_pipe_fmaheavy_subpipe_alulite`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog,
  § Static spec family versus measured leaf).
- **RTX 5090** — admission: `VIADD` belongs to the **5**-credit homogeneous class with
  `IADD32I`, `ISETP`, `IMNMX` and `VIMNMX` (shallow curve `47,48,49,50,51,52,54,56,…`,
  transition after N=5), not the ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090 GPR RAW**. In full-warp dependency chains, register `VIADD.U32` matches
  register `IADD` as both producer and consumer. The first consistently correct encoded
  stall is 4 with VIADD itself, IADD, FADD, FFMA, IMAD.LO and HADD2, and 5 with IADD3
  in either direction. VIADD's Ra and Rb give the same thresholds. In isolated pairs
  with IADD, IADD3 and IMAD.LO, negating Rb or using saturating S16x2 or U8x4 gives
  the same thresholds as ordinary U32 in that probe.
  [Method, controls and raw data](../scalar_gpr_raw_recheck_zh.md#viadd-的-gpr-转发域)

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a36`, `0xa36`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/viadd.md`](../../sm90/instr/viadd.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `VIADD` 2× |
| architecture note | [`sm100/instr/viadd.md`](../../sm100/instr/viadd.md) | mentions `VIADD` 2× |
| architecture note | [`sm103/instr/viadd.md`](../../sm103/instr/viadd.md) | mentions `VIADD` 2× |
| test / probe | [`tests/asm_construct/test_viadd.py`](../../../tests/asm_construct/test_viadd.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/archutil.py`](../../../tests/asm_construct/archutil.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_alu_throughput.py`](../../../tests/asm_construct/probe_scalar_alu_throughput.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `viadd__RRR_RRR` | `0x236` | `[/fmt] /ISAT("noisat"):isat :Rd [-] :Ra [-] :Rb` |
| `viadd__RUR_RUR` | `0x1c36` | `[/fmt] /ISAT("noisat"):isat :Rd [-] :Ra [-] :URb` |
| `viadd__RuIR_RIR` | `0x836` | `[/fmt] /ISAT("noisat"):isat :Rd [-] :Ra *:Sb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@VIADD_Ib`, ``SIDL_NAMES@VIADD_Rb`, ``SIDL_NAMES@VIADD_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`viadd__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [75:73] | `sz` | 3 | `fmt` |
| [80:80] | `ftz` | 1 | `isat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [39:32] | `Rb` | 8 | `Rb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rb@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_8(batch_t,usched_info,reuse_src_a,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `viadd__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `viadd__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `viadd__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `viadd__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `viadd__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `viadd__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `viadd__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-Rb) |
| `viadd__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nB) |
| `viadd__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `viadd__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `viadd__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `viadd__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `viadd__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `viadd__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `viadd__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `viadd__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |
| `viadd__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `viadd__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `viadd__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `viadd__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `viadd__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
