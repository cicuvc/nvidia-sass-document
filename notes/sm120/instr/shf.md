# SHF — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`SHF` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x219`, `0x419`, `0x819`, `0x1c19`, `0x1e19`, **5 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Funnel shift:** the 64-bit funnel is `{Rc, Ra}` — `Rc` is the **high** half, `Ra` the **low** half — and
`Rd` takes either half of the shifted 64-bit result ([`sm90/instr/shf.md`](../../sm90/instr/shf.md)
§ Funnel shift semantics (detailed)).

Four modifier axes select the operation: direction `dir` bit [76] (`.L` = 0 / `.R` = 1), `fmt` bits [74:73]
(`S64` = 0 / `U64` = 1 / `S32` = 2 / `U32` = 3, where `S*` shifts arithmetically and `U*` logically), the
half select `hilo` bit [80] (`HI` = 1), and `cw` bit [75] (`.C` default / `.W`).  The amount semantics
depend on the format pair: `.C` gives the full 0–63 for `U64`/`S64` but **clamps at 32** for `U32`/`S32`,
while `.W` wraps the amount at 32 (`amount & 0x1f`) regardless of format.

The sm_120 dump has 5 CLASS — `shf__RRR_RRR` (`0x219`), `shf__RUR_RUR` (`0x1c19`), `shf__RuIR_RIR`
(`0x819`, amount as an immediate), `shf__RRuI_RRI` (`0x419`, funnel high half as an immediate with the amount
in a register) and `shf__RRU_RRU` (`0x1e19`).  The constant-bank shapes of the sm_90 dump (`RCR` `0xa19`,
`RCxR` `0x1a19`, `RRC`, `RRCx`) are **absent**.  Idioms: `SHF.L.U32 Rd, Ra, N, RZ` is `Ra << N`; an unsigned
right shift puts the value in the high half, `SHF.R.U32.HI Rd, RZ, N, Rc`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — a 49-case GPU battery is all OK and pins the funnel orientation with an
  asymmetric pair (`Ra` = `0x89ABCDEF`, `Rc` = `0x01234567`), both directions and both halves
  ([`sm90/instr/shf.md`](../../sm90/instr/shf.md) § Format-boundary confirmation (SM120,
  `tests/asm_construct/test_shf.py`)).
- **RTX 5090** — the 32- and 64-bit formats are **not** aliases: at `0x28` `SHF.R.U32` shifts by 32 while
  `SHF.R.U64` shifts by 40, and `.W` at `0x20`/`0x23` equals `k` = 0/3; `.S32` behaves exactly like `.S64`
  (arithmetic over the full 64-bit funnel, sign from `Rc[31]`) even with a non-RZ `Ra`.  `.C` with a
  64-format matches the full-64 model at k = 0, 1, 31, 32, 40, 63 in both directions
  ([`sm90/instr/shf.md`](../../sm90/instr/shf.md) § Format-boundary confirmation).
- **RTX 5090** — the five opcodes are also pinned offline by the assembler's encoding self-check
  (`RRR` `0x219`, `RuIR` `0x819`, `RRuI` `0x419`, `RUR` `0x1c19`, `RRU` `0x1e19`)
  ([`../../../tests/asm_construct/test_shf.py`](../../../tests/asm_construct/test_shf.py)).
- **RTX 5090** — `SHF` is an ALU-Heavy producer: gap 2 into an ALU-Heavy consumer, 3 fine / 4 safe into
  ALU Lite and into FMA Lite ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the ALU-Heavy leaf it shares runs about 0.5 inst/clock and exposes an admission window of
  about 12 outstanding operations, `SHF` being one of the three named representatives; `SHF` also shows the
  same approximately two-clock simple-INT admission domain as `IADD3`/`LOP3`
  ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission, § Simple INT;
  [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).

## sm_90 ↔ sm_120

Present in both dumps: **9** sm_90 CLASS variant(s) vs **5** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`, `RRC_RRC`, `RRCx_RRCx`.

sm_90-only encodings: `0x1619`, `0x1a19`, `0x619`, `0xa19`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/shf.md`](../../sm90/instr/shf.md) | the mnemonic's authoritative measured-behaviour note; sections: § Funnel shift semantics (detailed), § Empirical confirmation (sm_90, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm89/scalar_math_pipelines.md`](../../sm89/scalar_math_pipelines.md) | mentions `SHF` 5× |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `SHF` 5× |
| architecture note | [`sm80/scalar_math_pipelines.md`](../../sm80/scalar_math_pipelines.md) | mentions `SHF` 4× |
| decoder | [`tools/decode_sgxt.py`](../../../tools/decode_sgxt.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_shf.py`](../../../tests/asm_construct/test_shf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ushf.py`](../../../tests/asm_construct/test_ushf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `shf__RRR_RRR` | `0x219` | `[/dir] /CWMode("C"):cw [/fmt] /HILO("LO"):hilo :Rd :Ra :Rb :Rc` |
| `shf__RRU_RRU` | `0x1e19` | `[/dir] /CWMode("C"):cw [/fmt] /HILO("LO"):hilo :Rd :Ra :Rb :URc` |
| `shf__RRuI_RRI` | `0x419` | `[/dir] /CWMode("C"):cw [/fmt] /HILO("LO"):hilo :Rd :Ra :Rb *:Sc` |
| `shf__RUR_RUR` | `0x1c19` | `[/dir] /CWMode("C"):cw [/fmt] /HILO("LO"):hilo :Rd :Ra :URb :Rc` |
| `shf__RuIR_RIR` | `0x819` | `[/dir] /CWMode("C"):cw [/fmt] /HILO("LO"):hilo :Rd :Ra *:Sb :Rc` |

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
| `SIDL_NAME` | ``SIDL_NAMES@SHF_Imm_Rc`, ``SIDL_NAMES@SHF_Rb_Imm`, ``SIDL_NAMES@SHF_Rb_Rc`, ``SIDL_NAMES@SHF_Rb_URc`, ``SIDL_NAMES@SHF_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`shf__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [76:76] | `memdesc` | 1 | `dir` |
| [75:75] | `sz` | 1 | `cw` |
| [74:73] | `space` | 2 | `fmt` |
| [80:80] | `ftz` | 1 | `hilo` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_7(batch_t,usched_info,reuse_src_a,reuse_src_b,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `shf__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shf__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shf__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `shf__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `shf__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `shf__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shf__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shf__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shf__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `shf__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `shf__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `shf__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shf__RRuI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shf__RRuI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shf__RRuI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `shf__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `shf__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shf__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shf__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shf__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `shf__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `shf__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `shf__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shf__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shf__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shf__RuIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `shf__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `shf__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `verified on SM120, RTX 5090`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
