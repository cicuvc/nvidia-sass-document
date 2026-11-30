# FSWZADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FSWZADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x822`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 swizzle-add:** `Rd = s_a·Ra + s_b·Rc`, where the per-quad-lane signs come from the
`npCtrl` operand: an immediate pattern in the `Rb` slot [39:32], not a register read (the
dumped CLASS declares no B source operand).  It renders as an 8-character `P`/`N`/`Z` string
= four base-4 pairs (`PP`=0, `PN`=1, `NP`=2, `ZP`=3); `lane%4` selects pair *k*, and pair
*ab* means *a* scales `Ra`, *b* scales `Rc` (`P`=+1, `N`=-1, `Z`=0).

Modifiers: `rnd` [79:78] (`Round1` = RN/RM/RP/RZ), `ftz` [80], and a two-bit `div` field
[81]+[77] that is not cosmetic: the dump spells the clear state `/DIV("nodiv")`, the measured
compute spelling is `.NDV` (the [77] `ndv` bit of the sm_75 dump) and the graphics spelling is
`.DXY` (both bits).  One CLASS only — no const-bank, immediate or uniform form — and the
cross-lane pixel-quad routing `npCtrl` presumably addresses is unreachable from compute.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — a clean hand-built ELF (`S2R` lane id + per-lane `LDG` of
  `Ra`/`Rc`) shows the `div` field as the master switch: `FSWZADD` without `.NDV` writes
  **0.0** for every tested `npCtrl` and modifier combination, while `FSWZADD.NDV` computes
  `Rd = s_a·Ra + s_b·Rc`, purely lane-local
  ([`sm90/instr/fswzadd.md`](../../sm90/instr/fswzadd.md) § Verified (SM120 empirical)).
- **RTX 5090** — the per-quad-lane pair semantics hold on hardware: `PPPPPPPP` = `Ra+Rc`,
  `NPPNNPPN` = `-Ra+Rc` / `+Ra-Rc` alternating per lane, `NPNPNPNP` = `Rc-Ra`, `ZPZPZPZP` =
  `Rc`; eight-lane power-of-two vectors give 15, -30, 60, -120, 240, -480, 960, -1920
  ([`test_fswzadd.py`](../../../tests/asm_construct/test_fswzadd.py)).
- **RTX 5090** — `Round1` behaves (1e8+1 → 100000000 at RN, 100000008 at RP, 100000000 at
  RM, ulp=8), `.FTZ` flushes denormals (1e-40 → 0) and NaN/Inf propagate
  ([`sm90/instr/fswzadd.md`](../../sm90/instr/fswzadd.md) § Verified (SM120 empirical)).
- **RTX 5090** — result readiness: `FSWZADD` reaches all four consumer leaves at gap 2 and,
  unlike `IDP`/`IMAD`/`IMUL`, does **not** expose the early `Ra` payload an underscheduled
  ALU-Heavy consumer reads ([`fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary
  32-bit result).
- **RTX 5090** — leaf counter: +128 FMA Heavy per 128-instruction stream, nothing on ALU
  Heavy, ALU Lite or FMA Lite ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md)
  § FMA Heavy subpipe of physical Shared FMA Heavy); family admission about 0.5 inst/clock
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission).
- **RTX 5090 (GB202, sm120 fragment shader)** — the graphics compiler emits `FSWZADD.DXY`
  as the final quad combine behind `dFdx`/`dFdy`: X = `PNNPPNNP`, Y = `PNPNNPNP`, `DXY` sets
  both `div` bits [81]/[77], and `fwidth` is `abs(dFdx) + abs(dFdy)`
  ([`sm75/instr/fswzadd.md`](../../sm75/instr/fswzadd.md) § Graphics derivative semantics).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fswzadd.md`](../../sm90/instr/fswzadd.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (inferred), § Constructed encodings (SYNTHETIC — round-trip only, not silicon-verified), § Verified (SM120 empirical, clean hand-built ELF, 2026-08) — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `2026-08` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm75/instr/fswzadd.md`](../../sm75/instr/fswzadd.md) | mentions `FSWZADD` 8× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `FSWZADD` 3× |
| architecture note | [`fmaheavy_latency.md`](../fmaheavy_latency.md) | mentions `FSWZADD` 3× |
| decoder | [`tools/decode_fswzadd.py`](../../../tools/decode_fswzadd.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_fswzadd.py`](../../../tests/asm_construct/test_fswzadd.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fmaheavy_latency.py`](../../../tests/asm_construct/probe_fmaheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fswzadd_` | `0x822` | `/FTZ("noftz"):ftz /Round1("RN"):rnd /DIV("nodiv"):div :Rd :Ra :Rc NP:npCtrl` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fswzadd_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [79:78] | `stride` | 2 | `rnd` |
| [81:81]+[77:77] | `div` | 2 | `div` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [39:32] | `Rb` | 8 | `npCtrl` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `fswzadd_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid div field value |
| `fswzadd_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fswzadd_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fswzadd_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `fswzadd_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `fswzadd_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
